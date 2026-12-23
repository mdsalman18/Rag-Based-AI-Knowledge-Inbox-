from typing import Literal
from pydantic import BaseModel, Field, model_validator


class IngestRequest(BaseModel):
    """Request body for POST /ingest."""

    type: Literal["note", "url"]
    content: str | None = None
    url: str | None = None

    @model_validator(mode="after")
    def validate_fields(self) -> "IngestRequest":
        if self.type == "note":
            if self.content is None or not self.content.strip():
                raise ValueError("content is required and cannot be blank for a note")
            self.content = self.content.strip()
        elif self.type == "url":
            if self.url is None or not self.url.strip():
                raise ValueError("url is required and cannot be blank for a url item")
            self.url = self.url.strip()
        return self


class IngestResponse(BaseModel):
    """Response body for POST /ingest."""

    id: str
    status: str
    duplicate: bool


class ItemSummary(BaseModel):
    """Summary of a saved item returned by GET /items."""

    id: str
    type: str
    title: str
    url: str | None = None
    preview: str
    status: str
    error: str | None = None
    progress: str | None = None
    chunk_count: int
    created_at: str


class ItemsListResponse(BaseModel):
    """Response body for GET /items."""

    items: list[ItemSummary]


class ItemDetail(ItemSummary):
    """Detailed item response for GET /items/{item_id}."""

    content: str


class ItemUpdateRequest(BaseModel):
    """Request body for PATCH /items/{item_id}."""

    title: str | None = Field(default=None, min_length=1, max_length=160)
    content: str | None = None

    @model_validator(mode="after")
    def validate_update(self) -> "ItemUpdateRequest":
        if self.title is not None:
            self.title = self.title.strip()
            if not self.title:
                raise ValueError("title cannot be blank")
        if self.content is not None:
            self.content = self.content.strip()
            if not self.content:
                raise ValueError("content cannot be blank")
        if self.title is None and self.content is None:
            raise ValueError("at least one of title or content is required")
        return self


class DeleteItemResponse(BaseModel):
    """Response body for DELETE /items/{item_id}."""

    deleted: bool
    id: str


class QueryRequest(BaseModel):
    """Request body for POST /query."""

    question: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_question(self) -> "QueryRequest":
        cleaned = self.question.strip()
        if len(cleaned) < 3:
            raise ValueError("question must be at least 3 non-whitespace characters")
        self.question = cleaned
        return self


class SourceItem(BaseModel):
    """Cited source chunk returned in POST /query."""

    marker: int
    item_id: str
    title: str
    url: str | None = None
    snippet: str
    similarity: float
    matched_by: list[str]


class TimingsMs(BaseModel):
    """Latency breakdown for a query in milliseconds."""

    embed: int
    retrieve: int
    generate: int


class QueryResponse(BaseModel):
    """Response body for POST /query."""

    answer: str
    answered: bool
    sources: list[SourceItem]
    timings_ms: TimingsMs

