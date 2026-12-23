import hashlib
import math
import re
import tempfile
import os

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services.ai_client import get_ai_client

_WORD_RE = re.compile(r"[a-z0-9]+")


def _deterministic_vector(text: str, dims: int = 768) -> list[float]:
    """Create a deterministic normalized vector from word tokens for offline tests."""
    vec = [0.0] * dims
    tokens = _WORD_RE.findall(text.lower())
    if not tokens:
        vec[0] = 1.0
        return vec
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 0 else vec


class FakeAIClient:
    """Offline AI client for deterministic tests without API keys or network."""

    def __init__(self, forced_answer: str | None = None) -> None:
        self.forced_answer = forced_answer

    async def embed_documents(self, chunks: list[str], title: str | None = None) -> list[list[float]]:
        return [_deterministic_vector(f"{title or ''} {chunk}") for chunk in chunks]

    async def embed_query(self, question: str) -> list[float]:
        return _deterministic_vector(question)

    async def generate_answer(self, system_prompt: str, user_prompt: str) -> str:
        if self.forced_answer is not None:
            return self.forced_answer
        return "Based on your saved notes, this topic is covered in [1]."


@pytest.fixture
def client():
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.environ["DB_PATH"] = db_path
    get_settings.cache_clear()

    fake_ai = FakeAIClient()
    app.dependency_overrides[get_ai_client] = lambda: fake_ai

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    get_settings.cache_clear()
    for suffix in ("", "-wal", "-shm"):
        path = db_path + suffix
        if os.path.exists(path):
            os.remove(path)

