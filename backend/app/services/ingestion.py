import hashlib
import logging
import time
from urllib.parse import urlsplit

import numpy as np

from app.db.database import get_connection
from app.db.repository import save_chunks, update_item_status
from app.logging_config import log_event
from app.services.ai_client import AIClient
from app.services.chunker import chunk_text
from app.services.url_fetcher import fetch_url_text

logger = logging.getLogger("app.ingestion")


def compute_content_hash(item_type: str, raw_value: str) -> str:
    """Compute a deterministic SHA-256 hash of normalized content or URL."""
    normalized = " ".join(raw_value.split()) if item_type == "note" else raw_value.strip()
    return hashlib.sha256(f"{item_type}:{normalized}".encode("utf-8")).hexdigest()


def derive_note_title(content: str) -> str:
    """Use the first non-empty line of a note as its title."""
    for line in content.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned[:80]
    return "Untitled Note"


def derive_url_title(url: str) -> str:
    """Fallback title from URL host and path before fetching."""
    parsed = urlsplit(url)
    return (parsed.netloc + parsed.path).strip("/")[:80] or url[:80]


async def ingest_item_background(item_id: str, db_path: str, ai_client: AIClient) -> None:
    """Fetch (if URL), chunk, embed, and store an item in the background."""
    start = time.perf_counter()
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return

        update_item_status(conn, item_id, "processing", progress="Starting...")
        log_event(logger, "ingest_started", item_id=item_id, status="processing")

        title = row["title"]
        text = row["content"]

        if row["type"] == "url":
            update_item_status(conn, item_id, "processing", progress="Fetching page...")
            title, text = await fetch_url_text(row["url"])
            update_item_status(conn, item_id, "processing", progress="Chunking text...", title=title, content=text)
            log_event(logger, "ingest_fetched", item_id=item_id, status="processing")
        else:
            update_item_status(conn, item_id, "processing", progress="Chunking text...")

        chunks = chunk_text(text)
        if not chunks:
            raise ValueError("No text chunks could be extracted from the content.")

        total_chunks = len(chunks)
        update_item_status(conn, item_id, "processing", progress=f"Embedding 0/{total_chunks} chunks...")

        def _on_embed_progress(done: int, total: int) -> None:
            update_item_status(conn, item_id, "processing", progress=f"Embedding {done}/{total} chunks...")

        try:
            vectors = await ai_client.embed_documents(chunks, title=title, on_progress=_on_embed_progress)
        except TypeError:
            vectors = await ai_client.embed_documents(chunks, title=title)
        if len(vectors) != total_chunks:
            raise RuntimeError("Embedding count did not match chunk count.")

        update_item_status(conn, item_id, "processing", progress="Saving to database...")
        records = [
            (idx, chunk, np.asarray(vec, dtype=np.float32).tobytes())
            for idx, (chunk, vec) in enumerate(zip(chunks, vectors))
        ]
        save_chunks(conn, item_id, records)
        update_item_status(conn, item_id, "ready", progress=None, chunk_count=total_chunks)

        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        log_event(logger, "ingest_completed", item_id=item_id, status="ready", duration_ms=duration_ms)
    except Exception as exc:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        error_msg = str(exc) or "Ingestion failed."
        update_item_status(conn, item_id, "failed", error=error_msg[:300])
        log_event(logger, "ingest_failed", level=logging.ERROR, item_id=item_id, status="failed", duration_ms=duration_ms)
    finally:
        conn.close()

