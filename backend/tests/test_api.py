from app.db.database import get_connection
from app.db.repository import create_item, mark_unfinished_items_failed


def test_ingest_note_duplicate_and_query(client) -> None:
    r1 = client.post("/ingest", json={"type": "note", "content": "FastAPI and SQLite power this RAG inbox."})
    assert r1.status_code == 202
    body1 = r1.json()
    assert body1["duplicate"] is False

    r_dup = client.post("/ingest", json={"type": "note", "content": "FastAPI and SQLite power this RAG inbox."})
    assert r_dup.status_code == 200
    assert r_dup.json()["duplicate"] is True
    assert r_dup.json()["id"] == body1["id"]

    items_res = client.get("/items")
    assert items_res.status_code == 200
    items = items_res.json()["items"]
    assert len(items) == 1
    assert items[0]["status"] == "ready"
    assert items[0]["chunk_count"] == 1

    q_ok = client.post("/query", json={"question": "What powers this RAG inbox?"})
    assert q_ok.status_code == 200
    q_data = q_ok.json()
    assert q_data["answered"] is True
    assert len(q_data["sources"]) == 1
    assert q_data["timings_ms"]["embed"] >= 0

    q_miss = client.post("/query", json={"question": "Quantum chromodynamics quarks"})
    assert q_miss.status_code == 200
    assert q_miss.json()["answered"] is False
    assert q_miss.json()["sources"] == []


def test_ingest_validation_and_error_format(client) -> None:
    r_blank = client.post("/ingest", json={"type": "note", "content": "   "})
    assert r_blank.status_code == 422
    assert r_blank.json()["error"]["code"] == "validation_error"
    assert "request_id" in r_blank.json()["error"]

    r_big = client.post("/ingest", json={"type": "note", "content": "x" * 20001})
    assert r_big.status_code == 413
    assert r_big.json()["error"]["code"] == "content_too_large"

    r_ssrf = client.post("/ingest", json={"type": "url", "url": "http://127.0.0.1:8000"})
    assert r_ssrf.status_code == 400
    assert r_ssrf.json()["error"]["code"] == "invalid_url"


def test_startup_recovery_marks_processing_items_failed(client) -> None:
    from app.config import get_settings

    conn = get_connection(get_settings().db_path)
    try:
        create_item(
            conn,
            "stuck-1",
            "note",
            "Stuck Note",
            None,
            "Some content",
            "hash-stuck-1",
            "processing",
            "2026-01-01T00:00:00Z",
        )
        updated = mark_unfinished_items_failed(conn)
        assert updated == 1
    finally:
        conn.close()

    items = client.get("/items").json()["items"]
    assert items[0]["status"] == "failed"
    assert "restart" in items[0]["error"].lower()


def test_item_crud_get_update_and_delete(client) -> None:
    r = client.post("/ingest", json={"type": "note", "content": "Original note content about SQLite."})
    assert r.status_code == 202
    item_id = r.json()["id"]

    detail = client.get(f"/items/{item_id}")
    assert detail.status_code == 200
    assert detail.json()["content"] == "Original note content about SQLite."

    # Update title + content -> re-indexes
    upd = client.patch(
        f"/items/{item_id}",
        json={"title": "Updated Title", "content": "Updated note content about FastAPI."},
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "Updated Title"

    refreshed = client.get(f"/items/{item_id}").json()
    assert refreshed["status"] == "ready"
    assert refreshed["content"] == "Updated note content about FastAPI."

    # Delete item -> gone from /items and /items/{id}
    dele = client.delete(f"/items/{item_id}")
    assert dele.status_code == 200
    assert dele.json()["deleted"] is True
    assert client.get("/items").json()["items"] == []
    assert client.get(f"/items/{item_id}").status_code == 404
    assert client.delete(f"/items/{item_id}").status_code == 404

