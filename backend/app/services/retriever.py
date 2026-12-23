from dataclasses import dataclass, field
import re
import sqlite3

import numpy as np

from app.db.repository import get_all_chunks_with_items, search_fts

RRF_K = 60
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "for", "from",
    "how", "in", "is", "it", "of", "on", "or", "that", "the", "this", "to",
    "was", "what", "when", "where", "which", "who", "why", "with",
}


@dataclass
class RetrievedChunk:
    """A retrieved chunk with similarity score and retrieval channels."""

    chunk_id: int
    item_id: str
    title: str
    url: str | None
    text: str
    similarity: float
    matched_by: list[str] = field(default_factory=list)


def clean_fts_query(question: str) -> str:
    """Build a safe FTS5 OR query from alphanumeric tokens in the question."""
    tokens = [t.lower() for t in _TOKEN_RE.findall(question)]
    keywords = [t for t in tokens if len(t) >= 2 and t not in _STOP_WORDS]
    if not keywords:
        keywords = [t for t in tokens if len(t) >= 2]
    if not keywords:
        return ""
    # Quote each token so FTS5 operators (AND, OR, NOT) and syntax cannot cause errors.
    unique = list(dict.fromkeys(keywords))[:12]
    return " OR ".join(f'"{tok}"' for tok in unique)


def retrieve_hybrid(
    conn: sqlite3.Connection,
    query_vector: list[float],
    question: str,
    top_k: int = 5,
) -> list[RetrievedChunk]:
    """Combine NumPy cosine similarity and SQLite FTS5 results via Reciprocal Rank Fusion."""
    rows = get_all_chunks_with_items(conn)
    if not rows:
        return []

    candidate_k = max(top_k * 4, 20)
    q_vec = np.asarray(query_vector, dtype=np.float32)
    q_norm = float(np.linalg.norm(q_vec))

    matrix = np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
    norms = np.linalg.norm(matrix, axis=1)
    denom = norms * (q_norm if q_norm > 0 else 1.0)
    similarities = np.where(denom > 0, (matrix @ q_vec) / denom, 0.0)

    by_id: dict[int, RetrievedChunk] = {}
    for row, sim in zip(rows, similarities):
        cid = int(row["chunk_id"])
        by_id[cid] = RetrievedChunk(
            chunk_id=cid,
            item_id=row["item_id"],
            title=row["title"],
            url=row["url"],
            text=row["text"],
            similarity=float(sim),
        )

    vector_ranked = sorted(by_id.values(), key=lambda c: c.similarity, reverse=True)[:candidate_k]
    rrf_scores: dict[int, float] = {}

    for rank, chunk in enumerate(vector_ranked, start=1):
        rrf_scores[chunk.chunk_id] = rrf_scores.get(chunk.chunk_id, 0.0) + 1.0 / (RRF_K + rank)
        chunk.matched_by.append("vector")

    fts_query = clean_fts_query(question)
    if fts_query:
        fts_rows = search_fts(conn, fts_query, limit=candidate_k)
        for rank, fts_row in enumerate(fts_rows, start=1):
            cid = int(fts_row["chunk_id"])
            if cid in by_id:
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (RRF_K + rank)
                if "keyword" not in by_id[cid].matched_by:
                    by_id[cid].matched_by.append("keyword")

    top_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)[:top_k]
    return [by_id[cid] for cid in top_ids]

