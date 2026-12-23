import pytest

from app.config import Settings
from app.errors import AIProviderError, RateLimitError
from app.services.ai_client import (
    GeminiAIClient,
    REQUEST_TIMEOUT_MS,
    _extract_retry_delay,
    _is_retryable,
)


def test_timeout_is_at_least_30_seconds() -> None:
    assert REQUEST_TIMEOUT_MS >= 30_000


def test_is_retryable_handles_504_and_deadline_exceeded() -> None:
    assert _is_retryable(RuntimeError("504 DEADLINE_EXCEEDED")) == (True, False)
    assert _is_retryable(RuntimeError("The read operation timed out")) == (True, False)
    assert _is_retryable(RuntimeError("429 Too Many Requests")) == (True, True)


@pytest.mark.anyio
async def test_generate_answer_falls_back_to_second_model(monkeypatch) -> None:
    client = GeminiAIClient(
        Settings(
            gemini_api_key="test-key",
            gemini_chat_model="primary-model",
            gemini_fallback_model="fallback-model",
        )
    )
    called_models: list[str] = []

    class FakeResp:
        text = "Fallback answer [1]."

    def fake_generate_content(model, contents, config):
        called_models.append(model)
        if model == "primary-model":
            raise RuntimeError("504 DEADLINE_EXCEEDED")
        return FakeResp()

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr("app.services.ai_client.asyncio.sleep", no_sleep)
    monkeypatch.setattr(client._client.models, "generate_content", fake_generate_content)

    answer = await client.generate_answer("sys", "user")
    assert answer == "Fallback answer [1]."
    assert called_models.count("primary-model") == 4
    assert called_models[-1] == "fallback-model"


@pytest.mark.anyio
async def test_generate_answer_raises_friendly_error_when_all_models_fail(monkeypatch) -> None:
    client = GeminiAIClient(
        Settings(
            gemini_api_key="test-key",
            gemini_chat_model="primary-model",
            gemini_fallback_model="fallback-model",
        )
    )

    def always_timeout(model, contents, config):
        raise RuntimeError("504 DEADLINE_EXCEEDED internal raw trace")

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr("app.services.ai_client.asyncio.sleep", no_sleep)
    monkeypatch.setattr(client._client.models, "generate_content", always_timeout)

    with pytest.raises(AIProviderError) as exc_info:
        await client.generate_answer("sys", "user")

    msg = exc_info.value.message
    assert "timed out" in msg.lower()
    assert "internal raw trace" not in msg


def test_extract_retry_delay_parses_seconds() -> None:
    assert _extract_retry_delay(RuntimeError("429 Quota exceeded. Please retry in 12.5s.")) == 13.5
    assert _extract_retry_delay(RuntimeError("{'retryDelay': '20s'}")) == 21.0
    assert _extract_retry_delay(RuntimeError("429 rate limit")) is None


@pytest.mark.anyio
async def test_embed_documents_batches_without_fixed_pause_and_waits_on_429(monkeypatch) -> None:
    client = GeminiAIClient(Settings(gemini_api_key="test-key"))
    sleep_calls: list[float] = []
    attempts = 0

    class FakeEmb:
        values = [0.1] * 768

    class FakeResp:
        def __init__(self, count: int) -> None:
            self.embeddings = [FakeEmb() for _ in range(count)]

    def fake_embed(model, contents, config):
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 7.0s")
        return FakeResp(len(contents))

    async def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr("app.services.ai_client.asyncio.sleep", fake_sleep)
    monkeypatch.setattr(client._client.models, "embed_content", fake_embed)

    chunks = [f"chunk {i}" for i in range(70)]  # 2 batches: 64 + 6
    vectors = await client.embed_documents(chunks, title="Test")
    assert len(vectors) == 70
    assert sleep_calls == [8.0]


@pytest.mark.anyio
async def test_embed_documents_raises_friendly_rate_limit_when_exhausted(monkeypatch) -> None:
    client = GeminiAIClient(Settings(gemini_api_key="test-key"))

    def always_429(model, contents, config):
        raise RuntimeError("429 raw internal quota details")

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("app.services.ai_client.asyncio.sleep", no_sleep)
    monkeypatch.setattr(client._client.models, "embed_content", always_429)

    with pytest.raises(RateLimitError) as exc_info:
        await client.embed_documents(["chunk 1"])

    assert "rate limit" in exc_info.value.message.lower()
    assert "raw internal quota details" not in exc_info.value.message

