from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status

from app.config import Settings, get_settings
from app.db.database import get_connection
from app.db.repository import create_item, find_item_by_hash, reset_item_for_retry
from app.errors import ContentTooLargeError
from app.schemas import IngestRequest, IngestResponse
from app.services.ai_client import AIClient, get_ai_client
from app.services.ingestion import (
    compute_content_hash,
    derive_note_title,
    derive_url_title,
    ingest_item_background,
)
from app.services.url_fetcher import validate_url

router = APIRouter()
MAX_NOTE_CHARS = 20_000


@router.post("/ingest", response_model=IngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_item(
    payload: IngestRequest,
    background_tasks: BackgroundTasks,
    response: Response,
    settings: Settings = Depends(get_settings),
    ai_client: AIClient = Depends(get_ai_client),
) -> IngestResponse:
    """Queue a note or URL for background ingestion, or return existing duplicate."""
    if payload.type == "note":
        assert payload.content is not None
        if len(payload.content) > MAX_NOTE_CHARS:
            raise ContentTooLargeError(f"Note must be {MAX_NOTE_CHARS} characters or fewer.")
        raw_for_hash = payload.content
        title = derive_note_title(payload.content)
        url = None
        content = payload.content
    else:
        assert payload.url is not None
        url = validate_url(payload.url)
        raw_for_hash = url
        title = derive_url_title(url)
        content = ""

    content_hash = compute_content_hash(payload.type, raw_for_hash)
    conn = get_connection(settings.db_path)
    try:
        existing = find_item_by_hash(conn, content_hash)
        if existing is not None:
            if existing["status"] == "failed":
                reset_item_for_retry(conn, existing["id"])
                background_tasks.add_task(ingest_item_background, existing["id"], settings.db_path, ai_client)
                return IngestResponse(id=existing["id"], status="pending", duplicate=False)

            response.status_code = status.HTTP_200_OK
            return IngestResponse(id=existing["id"], status=existing["status"], duplicate=True)

        item_id = uuid.uuid4().hex
        created_at = datetime.now(timezone.utc).isoformat()
        create_item(
            conn=conn,
            item_id=item_id,
            item_type=payload.type,
            title=title,
            url=url,
            content=content,
            content_hash=content_hash,
            status="pending",
            created_at=created_at,
        )
    finally:
        conn.close()

    background_tasks.add_task(ingest_item_background, item_id, settings.db_path, ai_client)
    return IngestResponse(id=item_id, status="pending", duplicate=False)

