from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.config import Settings, get_settings
from app.db.database import get_connection
from app.db.repository import delete_item, get_item_by_id, list_items, update_item_status
from app.errors import ContentTooLargeError
from app.schemas import (
    DeleteItemResponse,
    ItemDetail,
    ItemsListResponse,
    ItemSummary,
    ItemUpdateRequest,
)
from app.services.ai_client import AIClient, get_ai_client
from app.services.ingestion import compute_content_hash, ingest_item_background

router = APIRouter()
PREVIEW_CHARS = 180
MAX_NOTE_CHARS = 20_000


def _make_preview(content: str) -> str:
    single_line = " ".join(content.split())
    if len(single_line) <= PREVIEW_CHARS:
        return single_line
    return single_line[: PREVIEW_CHARS - 3] + "..."


def _to_summary(row) -> ItemSummary:
    return ItemSummary(
        id=row["id"],
        type=row["type"],
        title=row["title"],
        url=row["url"],
        preview=_make_preview(row["content"]),
        status=row["status"],
        error=row["error"],
        progress=row["progress"],
        chunk_count=row["chunk_count"],
        created_at=row["created_at"],
    )


@router.get("/items", response_model=ItemsListResponse)
async def get_items(settings: Settings = Depends(get_settings)) -> ItemsListResponse:
    """List all saved items ordered newest first."""
    conn = get_connection(settings.db_path)
    try:
        rows = list_items(conn)
    finally:
        conn.close()

    return ItemsListResponse(items=[_to_summary(row) for row in rows])


@router.get("/items/{item_id}", response_model=ItemDetail)
async def get_item(item_id: str, settings: Settings = Depends(get_settings)) -> ItemDetail:
    """Fetch a single saved item including its full content."""
    conn = get_connection(settings.db_path)
    try:
        row = get_item_by_id(conn, item_id)
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Item not found.")
    summary = _to_summary(row)
    return ItemDetail(**summary.model_dump(), content=row["content"])


@router.patch("/items/{item_id}", response_model=ItemSummary)
async def update_item(
    item_id: str,
    payload: ItemUpdateRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    ai_client: AIClient = Depends(get_ai_client),
) -> ItemSummary:
    """Update an item's title and/or note content (re-indexing content changes)."""
    conn = get_connection(settings.db_path)
    try:
        row = get_item_by_id(conn, item_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Item not found.")

        if payload.content is not None:
            if row["type"] != "note":
                raise HTTPException(status_code=400, detail="Only note content can be edited.")
            if len(payload.content) > MAX_NOTE_CHARS:
                raise ContentTooLargeError(f"Note must be {MAX_NOTE_CHARS} characters or fewer.")
            new_title = payload.title if payload.title is not None else row["title"]
            new_hash = compute_content_hash("note", payload.content)
            update_item_status(
                conn,
                item_id,
                status="pending",
                progress="Queued for re-indexing...",
                title=new_title,
                content=payload.content,
                content_hash=new_hash,
                chunk_count=0,
            )
            background_tasks.add_task(ingest_item_background, item_id, settings.db_path, ai_client)
        else:
            update_item_status(
                conn,
                item_id,
                status=row["status"],
                error=row["error"],
                progress=row["progress"],
                title=payload.title,
            )

        updated = get_item_by_id(conn, item_id)
        assert updated is not None
        return _to_summary(updated)
    finally:
        conn.close()


@router.delete("/items/{item_id}", response_model=DeleteItemResponse)
async def remove_item(item_id: str, settings: Settings = Depends(get_settings)) -> DeleteItemResponse:
    """Delete a saved item and its indexed chunks."""
    conn = get_connection(settings.db_path)
    try:
        deleted = delete_item(conn, item_id)
    finally:
        conn.close()
    if not deleted:
        raise HTTPException(status_code=404, detail="Item not found.")
    return DeleteItemResponse(deleted=True, id=item_id)

