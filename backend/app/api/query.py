import logging
import time

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.db.database import get_connection
from app.logging_config import log_event
from app.schemas import QueryRequest, QueryResponse
from app.services.ai_client import AIClient, get_ai_client
from app.services.rag import answer_question

router = APIRouter()
logger = logging.getLogger("app.query")


@router.post("/query", response_model=QueryResponse)
async def query_knowledge_base(
    payload: QueryRequest,
    settings: Settings = Depends(get_settings),
    ai_client: AIClient = Depends(get_ai_client),
) -> QueryResponse:
    """Answer a question over ready saved items using hybrid RAG."""
    start = time.perf_counter()
    conn = get_connection(settings.db_path)
    try:
        result = await answer_question(payload.question, conn, ai_client, settings)
    finally:
        conn.close()

    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    log_event(
        logger,
        "query_completed",
        duration_ms=duration_ms,
        status="answered" if result.answered else "unanswered",
    )
    return result

