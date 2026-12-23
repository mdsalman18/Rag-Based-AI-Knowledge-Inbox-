import asyncio
import logging
import re
from typing import Callable, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import Settings, get_settings
from app.errors import AIProviderError, RateLimitError

logger = logging.getLogger("app.ai_client")

EMBED_BATCH_SIZE = 64
EMBED_DIMENSIONS = 768
MAX_OUTPUT_TOKENS = 512
MAX_RETRIES = 3
MAX_RETRY_DELAY_SEC = 65.0
REQUEST_TIMEOUT_MS = 35_000
_RETRY_DELAY_RE = re.compile(r"(?:retry\s+in\s+|retrydelay['\":\s]+)(\d+(?:\.\d+)?)s", re.IGNORECASE)


class AIClient(Protocol):
    """Minimal interface so we can swap Gemini for another provider or a test fake."""

    async def embed_documents(self, chunks: list[str], title: str | None = None) -> list[list[float]]:
        ...

    async def embed_query(self, question: str) -> list[float]:
        ...

    async def generate_answer(self, system_prompt: str, user_prompt: str) -> str:
        ...


def _is_retryable(exc: Exception) -> tuple[bool, bool]:
    """Return (is_retryable, is_rate_limit) for an exception."""
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None) or 0
        if code == 429:
            return True, True
        if 500 <= code < 600:
            return True, False
        return False, False
    msg = str(exc).lower()
    if "429" in msg or "rate" in msg or "quota" in msg:
        return True, True
    if any(tok in msg for tok in ("500", "502", "503", "504", "deadline", "timeout", "timed out")):
        return True, False
    return False, False


def _extract_retry_delay(exc: Exception) -> float | None:
    """Parse suggested retry delay in seconds from a 429 error message, if present."""
    match = _RETRY_DELAY_RE.search(str(exc))
    if not match:
        return None
    seconds = float(match.group(1))
    return min(max(seconds + 1.0, 1.0), MAX_RETRY_DELAY_SEC)


class GeminiAIClient:
    """Google Gemini implementation of AIClient using the google-genai SDK."""

    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise AIProviderError("GEMINI_API_KEY is not configured.")
        self._chat_model = settings.gemini_chat_model
        self._fallback_model = settings.gemini_fallback_model.strip()
        self._embed_model = settings.gemini_embed_model
        self._client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
        )

    async def _with_retry(self, fn):
        last_exc: Exception | None = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                return await asyncio.to_thread(fn)
            except Exception as exc:
                last_exc = exc
                retryable, is_rate_limit = _is_retryable(exc)
                if not retryable or attempt == MAX_RETRIES:
                    logger.error("Gemini request failed: %s", exc)
                    if is_rate_limit:
                        raise RateLimitError(
                            "AI rate limit reached. Please try again in a minute."
                        ) from exc
                    raise AIProviderError(
                        "The AI service timed out or is temporarily unavailable. Please try again."
                    ) from exc
                suggested = _extract_retry_delay(exc) if is_rate_limit else None
                delay = suggested if suggested is not None else float(2**attempt)
                logger.warning("Gemini transient error (attempt %d/%d), retrying in %.1fs", attempt + 1, MAX_RETRIES, delay)
                await asyncio.sleep(delay)
        logger.error("Gemini request failed: %s", last_exc)
        raise AIProviderError("The AI service timed out or is temporarily unavailable. Please try again.")

    async def embed_documents(
        self,
        chunks: list[str],
        title: str | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> list[list[float]]:
        if not chunks:
            return []
        doc_title = title.strip() if title and title.strip() else "none"
        all_vectors: list[list[float]] = []
        total = len(chunks)

        for i in range(0, total, EMBED_BATCH_SIZE):
            batch = chunks[i : i + EMBED_BATCH_SIZE]
            # Wrap each chunk in its own Content so gemini-embedding-2 returns one vector per chunk.
            contents = [
                types.Content(
                    parts=[types.Part.from_text(text=f"title: {doc_title} | text: {chunk}")]
                )
                for chunk in batch
            ]
            response = await self._with_retry(
                lambda c=contents: self._client.models.embed_content(
                    model=self._embed_model,
                    contents=c,
                    config=types.EmbedContentConfig(output_dimensionality=EMBED_DIMENSIONS),
                )
            )
            all_vectors.extend([list(emb.values) for emb in response.embeddings])
            if on_progress is not None:
                on_progress(len(all_vectors), total)

        return all_vectors

    async def embed_query(self, question: str) -> list[float]:
        content = types.Content(
            parts=[types.Part.from_text(text=f"task: question answering | query: {question}")]
        )
        response = await self._with_retry(
            lambda: self._client.models.embed_content(
                model=self._embed_model,
                contents=[content],
                config=types.EmbedContentConfig(output_dimensionality=EMBED_DIMENSIONS),
            )
        )
        return list(response.embeddings[0].values)

    async def generate_answer(self, system_prompt: str, user_prompt: str) -> str:
        models = [self._chat_model]
        if self._fallback_model and self._fallback_model != self._chat_model:
            models.append(self._fallback_model)

        last_err: Exception | None = None
        for idx, model_name in enumerate(models):
            try:
                response = await self._with_retry(
                    lambda m=model_name: self._client.models.generate_content(
                        model=m,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            temperature=0.2,
                            max_output_tokens=MAX_OUTPUT_TOKENS,
                        ),
                    )
                )
                return (response.text or "").strip()
            except (AIProviderError, RateLimitError) as exc:
                last_err = exc
                if idx + 1 < len(models):
                    logger.warning(
                        "Primary model %s failed; falling back to %s",
                        model_name,
                        models[idx + 1],
                    )
        assert last_err is not None
        raise last_err


def get_ai_client() -> AIClient:
    """FastAPI dependency returning the configured AI client."""
    return GeminiAIClient(get_settings())

