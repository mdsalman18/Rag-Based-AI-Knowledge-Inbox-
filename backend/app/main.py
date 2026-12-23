from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ingest, items, query
from app.config import get_settings
from app.db.database import get_connection, init_db
from app.db.repository import mark_unfinished_items_failed
from app.errors import register_error_handlers
from app.logging_config import RequestIdMiddleware, configure_logging, log_event

logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite schema and recover interrupted background jobs on startup."""
    settings = get_settings()
    init_db(settings.db_path)
    conn = get_connection(settings.db_path)
    try:
        recovered = mark_unfinished_items_failed(conn)
        if recovered:
            log_event(logger, "startup_recovered_items", status=f"marked_{recovered}_failed")
    finally:
        conn.close()
    log_event(logger, "startup_complete")
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    configure_logging()
    settings = get_settings()

    app = FastAPI(title="AI Knowledge Inbox", version="0.1.0", lifespan=lifespan)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(ingest.router)
    app.include_router(items.router)
    app.include_router(query.router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

