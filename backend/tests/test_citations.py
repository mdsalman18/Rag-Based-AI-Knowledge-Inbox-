import sqlite3
import pytest

from app.config import Settings
from app.db.database import init_db
from app.services.rag import NO_ANSWER_MESSAGE, answer_question, filter_citations
from app.services.retriever import RetrievedChunk
from tests.conftest import FakeAIClient


def _sample_chunks() -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk_id=1,
            item_id="item1",
            title="Note One",
            url=None,
            text="FastAPI uses Pydantic for validation.",
            similarity=0.91,
            matched_by=["vector", "keyword"],
        ),
        RetrievedChunk(
            chunk_id=2,
            item_id="item2",
            title="Note Two",
            url="https://example.com",
            text="SQLite stores embeddings as float32 BLOBs.",
            similarity=0.82,
            matched_by=["vector"],
        ),
    ]


def test_filter_citations_removes_invalid_and_unused_sources() -> None:
    chunks = _sample_chunks()
    cleaned, sources = filter_citations(
        "SQLite stores embeddings [2] and hallucinates [99] and [0].",
        chunks,
    )
    assert "[99]" not in cleaned
    assert "[0]" not in cleaned
    assert "[2]" in cleaned
    assert len(sources) == 1
    assert sources[0].marker == 2
    assert sources[0].item_id == "item2"


def test_filter_citations_handles_grouped_markers() -> None:
    chunks = _sample_chunks()
    cleaned, sources = filter_citations(
        "Both frameworks are used [1, 2] and one is invalid [2, 99].",
        chunks,
    )
    assert cleaned == "Both frameworks are used [1][2] and one is invalid [2]."
    assert [s.marker for s in sources] == [1, 2]


def test_filter_citations_strips_preamble_and_markdown_stars() -> None:
    chunks = _sample_chunks()
    cleaned, sources = filter_citations(
        "Based on the provided context:\n\n**FastAPI** uses *Pydantic* [1].",
        chunks,
    )
    assert "Based on the provided" not in cleaned
    assert "**" not in cleaned
    assert "*" not in cleaned
    assert cleaned.startswith("FastAPI uses Pydantic [1].")
    assert [s.marker for s in sources] == [1]


@pytest.mark.anyio
async def test_answer_question_rejects_uncited_answer(tmp_path) -> None:
    db_path = str(tmp_path / "uncited.db")
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        import numpy as np
        from app.db.repository import create_item, save_chunks
        from tests.conftest import _deterministic_vector

        create_item(conn, "i1", "note", "Python", None, "Python is a language.", "h1", "ready", "2026-01-01T00:00:00Z")
        vec = np.asarray(_deterministic_vector("Python is a language."), dtype=np.float32).tobytes()
        save_chunks(conn, "i1", [(0, "Python is a language.", vec)])

        res = await answer_question(
            "Is Python a language?",
            conn,
            FakeAIClient(forced_answer="Python is a programming language with no citations."),
            Settings(db_path=db_path, min_similarity=0.1),
        )
        assert res.answered is False
        assert res.answer == NO_ANSWER_MESSAGE
        assert res.sources == []
    finally:
        conn.close()


@pytest.mark.anyio
async def test_answer_question_refuses_when_empty_db(tmp_path) -> None:
    db_path = str(tmp_path / "empty.db")
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        res = await answer_question(
            "What is FastAPI?",
            conn,
            FakeAIClient(),
            Settings(db_path=db_path, min_similarity=0.35),
        )
        assert res.answered is False
        assert res.answer == NO_ANSWER_MESSAGE
        assert res.sources == []
    finally:
        conn.close()


@pytest.mark.anyio
async def test_answer_question_refuses_when_llm_says_insufficient(tmp_path) -> None:
    db_path = str(tmp_path / "insufficient.db")
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        import numpy as np
        from app.db.repository import create_item, save_chunks
        from tests.conftest import _deterministic_vector

        create_item(conn, "i1", "note", "Python", None, "Python is a language.", "h1", "ready", "2026-01-01T00:00:00Z")
        vec = np.asarray(_deterministic_vector("Python is a language."), dtype=np.float32).tobytes()
        save_chunks(conn, "i1", [(0, "Python is a language.", vec)])

        res = await answer_question(
            "Is Python a language?",
            conn,
            FakeAIClient(forced_answer="INSUFFICIENT_CONTEXT"),
            Settings(db_path=db_path, min_similarity=0.1),
        )
        assert res.answered is False
        assert res.sources == []
    finally:
        conn.close()


@pytest.mark.anyio
async def test_answer_question_preserves_conflicting_figures_and_citations(tmp_path) -> None:
    db_path = str(tmp_path / "conflict.db")
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        import numpy as np
        from app.db.repository import create_item, save_chunks
        from tests.conftest import _deterministic_vector

        note1 = "In 2021, Agency A reported 4.2 million deaths per year from ambient air pollution."
        note2 = "In 2023, Study B estimated 8.1 million deaths annually from air pollution."
        create_item(conn, "i1", "note", "Agency A Report", None, note1, "h1", "ready", "2026-01-01T00:00:00Z")
        create_item(conn, "i2", "note", "Study B Report", None, note2, "h2", "ready", "2026-01-01T00:00:00Z")
        save_chunks(conn, "i1", [(0, note1, np.asarray(_deterministic_vector(note1), dtype=np.float32).tobytes())])
        save_chunks(conn, "i2", [(0, note2, np.asarray(_deterministic_vector(note2), dtype=np.float32).tobytes())])

        class CapturingAI(FakeAIClient):
            def __init__(self) -> None:
                super().__init__()
                self.seen_system = ""

            async def generate_answer(self, system_prompt: str, user_prompt: str) -> str:
                self.seen_system = system_prompt
                return (
                    "- Agency A (2021): 4.2 million deaths per year [1]\n"
                    "- Study B (2023): 8.1 million deaths annually [2]"
                )

        ai = CapturingAI()
        res = await answer_question(
            "How many people die from air pollution each year?",
            conn,
            ai,
            Settings(db_path=db_path, min_similarity=0.1, top_k=8),
        )
        assert "Copy numbers, dates, names, and units exactly" in ai.seen_system
        assert "list each value with who said it" in ai.seen_system
        assert res.answered is True
        assert "4.2 million" in res.answer
        assert "8.1 million" in res.answer
        assert len(res.sources) == 2
    finally:
        conn.close()

