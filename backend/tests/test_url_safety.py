import httpx
import pytest

from app.errors import InvalidUrlError
from app.services.url_fetcher import _extract_readable_text, fetch_url_text, validate_url


@pytest.mark.parametrize(
    "bad_url",
    [
        "ftp://example.com/file.txt",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://localhost:8000/test",
        "http://127.0.0.1/admin",
        "http://[::1]:8080/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/",
        "http://user:pass@example.com/",
    ],
)
def test_validate_url_blocks_unsafe_urls(bad_url: str) -> None:
    with pytest.raises(InvalidUrlError):
        validate_url(bad_url)


def test_validate_url_allows_public_ip() -> None:
    assert validate_url("https://93.184.216.34/article") == "https://93.184.216.34/article"


def test_extract_readable_text_strips_boilerplate() -> None:
    html = b"""
    <html>
      <head><title>Sample Page</title><style>body { color: red; }</style></head>
      <body>
        <nav>Home | About</nav>
        <div id="toc">Contents</div>
        <main>
          <p>SQLite supports FTS5 full-text search.<sup class="reference">[1]</sup></p>
          <span class="mw-editsection">[edit]</span>
        </main>
        <div class="reflist">Reference 1</div>
        <div class="navbox">Navbox</div>
        <script>console.log("ignore me");</script>
      </body>
    </html>
    """
    title, text = _extract_readable_text(html, "text/html", "example.com")
    assert title == "Sample Page"
    assert "SQLite supports FTS5 full-text search." in text
    assert "ignore me" not in text
    assert "Home | About" not in text
    assert "Reference 1" not in text
    assert "Navbox" not in text
    assert "[edit]" not in text
    assert "Contents" not in text


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status_code", "expected_fragment"),
    [
        (403, "blocked access (HTTP 403)"),
        (404, "Page not found (HTTP 404)"),
    ],
)
async def test_fetch_url_friendly_http_errors(monkeypatch, status_code: int, expected_fragment: str) -> None:
    monkeypatch.setattr("app.services.url_fetcher.validate_url", lambda u: u)

    class FakeResponse:
        is_redirect = False

        def raise_for_status(self):
            req = httpx.Request("GET", "https://example.com")
            resp = httpx.Response(status_code, request=req)
            raise httpx.HTTPStatusError("err", request=req, response=resp)

    class FakeStream:
        async def __aenter__(self):
            return FakeResponse()

        async def __aexit__(self, *args):
            return False

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, *args, **kwargs):
            return FakeStream()

    monkeypatch.setattr("app.services.url_fetcher.httpx.AsyncClient", FakeAsyncClient)

    with pytest.raises(ValueError, match=expected_fragment.replace("(", r"\(").replace(")", r"\)")):
        await fetch_url_text("https://example.com")


@pytest.mark.anyio
async def test_fetch_url_friendly_timeout_error(monkeypatch) -> None:
    monkeypatch.setattr("app.services.url_fetcher.validate_url", lambda u: u)

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, *args, **kwargs):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr("app.services.url_fetcher.httpx.AsyncClient", FakeAsyncClient)

    with pytest.raises(ValueError, match="Timed out while fetching the URL"):
        await fetch_url_text("https://example.com")

