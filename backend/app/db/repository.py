import sqlite3
from typing import Any


def find_item_by_hash(conn: sqlite3.Connection, content_hash: str) -> sqlite3.Row | None:
    """Return the most recent item matching content_hash, or None."""
    return conn.execute(
        "SELECT * FROM items WHERE content_hash = ? ORDER BY created_at DESC LIMIT 1",
        (content_hash,),
    ).fetchone()


def create_item(
    conn: sqlite3.Connection,
    item_id: str,
    item_type: str,
    title: str,
    url: str | None,
    content: str,
    content_hash: str,
    status: str,
    created_at: str,
) -> None:
    """Insert a new item row."""
    conn.execute(
        """
        INSERT INTO items (id, type, title, url, content, content_hash, status, error, chunk_count, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 0, ?)
        """,
        (item_id, item_type, title, url, content, content_hash, status, created_at),
    )
    conn.commit()


def update_item_status(
    conn: sqlite3.Connection,
    item_id: str,
    status: str,
    error: str | None = None,
    progress: str | None = None,
    title: str | None = None,
    content: str | None = None,
    content_hash: str | None = None,
    chunk_count: int | None = None,
) -> None:
    """Update status and optional metadata fields for an item."""
    fields: list[str] = ["status = ?", "error = ?", "progress = ?"]
    params: list[Any] = [status, error, progress]

    if title is not None:
        fields.append("title = ?")
        params.append(title)
    if content is not None:
        fields.append("content = ?")
        params.append(content)
    if content_hash is not None:
        fields.append("content_hash = ?")
        params.append(content_hash)
    if chunk_count is not None:
        fields.append("chunk_count = ?")
        params.append(chunk_count)

    params.append(item_id)
    conn.execute(f"UPDATE items SET {', '.join(fields)} WHERE id = ?", params)
    conn.commit()


def reset_item_for_retry(conn: sqlite3.Connection, item_id: str) -> None:
    """Reset a failed item back to pending so it can be retried."""
    conn.execute(
        "UPDATE items SET status = 'pending', error = NULL WHERE id = ?",
        (item_id,),
    )
    conn.commit()


def mark_unfinished_items_failed(conn: sqlite3.Connection) -> int:
    """Mark any pending or processing items as failed on server startup."""
    cursor = conn.execute(
        """
        UPDATE items
        SET status = 'failed',
            progress = NULL,
            error = 'Interrupted by server restart. Submit again to retry.'
        WHERE status IN ('pending', 'processing')
        """
    )
    conn.commit()
    return cursor.rowcount


def list_items(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Return all items ordered newest first."""
    return conn.execute(
        "SELECT id, type, title, url, content, status, error, progress, chunk_count, created_at "
        "FROM items ORDER BY created_at DESC"
    ).fetchall()


def get_item_by_id(conn: sqlite3.Connection, item_id: str) -> sqlite3.Row | None:
    """Return a single item row by id, or None."""
    return conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()


def delete_item(conn: sqlite3.Connection, item_id: str) -> bool:
    """Delete an item and its FTS/chunk rows. Return True if a row was deleted."""
    conn.execute("DELETE FROM chunks_fts WHERE item_id = ?", (item_id,))
    cursor = conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
    conn.commit()
    return cursor.rowcount > 0


def save_chunks(
    conn: sqlite3.Connection,
    item_id: str,
    chunks_with_embeddings: list[tuple[int, str, bytes]],
) -> None:
    """Replace chunks and FTS entries for an item in a single transaction."""
    conn.execute("DELETE FROM chunks_fts WHERE item_id = ?", (item_id,))
    conn.execute("DELETE FROM chunks WHERE item_id = ?", (item_id,))

    for chunk_index, text, embedding_blob in chunks_with_embeddings:
        cursor = conn.execute(
            "INSERT INTO chunks (item_id, chunk_index, text, embedding) VALUES (?, ?, ?, ?)",
            (item_id, chunk_index, text, embedding_blob),
        )
        chunk_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO chunks_fts (chunk_id, item_id, text) VALUES (?, ?, ?)",
            (chunk_id, item_id, text),
        )
    conn.commit()


def get_all_chunks_with_items(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Fetch all chunks joined with ready items for vector similarity search."""
    return conn.execute(
        """
        SELECT c.id AS chunk_id, c.item_id, c.chunk_index, c.text, c.embedding,
               i.title, i.url
        FROM chunks c
        JOIN items i ON i.id = c.item_id
        WHERE i.status = 'ready'
        """
    ).fetchall()


def search_fts(conn: sqlite3.Connection, fts_query: str, limit: int = 20) -> list[sqlite3.Row]:
    """Run an FTS5 MATCH query over ready item chunks, ordered by BM25 rank."""
    return conn.execute(
        """
        SELECT f.chunk_id, f.item_id, bm25(chunks_fts) AS rank
        FROM chunks_fts f
        JOIN items i ON i.id = f.item_id
        WHERE chunks_fts MATCH ? AND i.status = 'ready'
        ORDER BY rank
        LIMIT ?
        """,
        (fts_query, limit),
    ).fetchall()

