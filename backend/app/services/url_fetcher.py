import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.errors import InvalidUrlError

MAX_REDIRECTS = 5
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024  # 2 MB
REQUEST_TIMEOUT_SEC = 10.0
ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain", "text/markdown")


def _is_blocked_ip(ip_str: str) -> bool:
    """Return True if the IP address is private, loopback, link-local, or reserved."""
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def validate_url(url: str) -> str:
    """Validate URL scheme, host, and resolved IP addresses against SSRF."""
    parsed = urlsplit(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise InvalidUrlError("Only http and https URLs are allowed.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise InvalidUrlError("URL must include a valid host without credentials.")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addr_info = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise InvalidUrlError(f"Could not resolve host: {parsed.hostname}") from exc

    if not addr_info:
        raise InvalidUrlError(f"Could not resolve host: {parsed.hostname}")

    for _, _, _, _, sockaddr in addr_info:
        ip_str = sockaddr[0]
        if _is_blocked_ip(ip_str):
            raise InvalidUrlError("URLs pointing to private, loopback, or reserved networks are not allowed.")

    return url.strip()


def _extract_readable_text(raw_bytes: bytes, content_type: str, fallback_title: str) -> tuple[str, str]:
    """Extract (title, text) from HTML or plain text bytes."""
    decoded = raw_bytes.decode("utf-8", errors="replace")
    if content_type in ("text/plain", "text/markdown"):
        text = decoded.strip()
        if not text:
            raise ValueError("Fetched page contained no readable text.")
        return fallback_title, text

    soup = BeautifulSoup(decoded, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else fallback_title
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside", "svg", "form"]):
        tag.decompose()
    for selector in (
        "[role='navigation']",
        ".mw-editsection",
        ".mw-jump-link",
        ".navbox",
        ".vertical-navbox",
        ".sistersitebox",
        ".reflist",
        ".references",
        ".refbegin",
        ".mw-references-wrap",
        ".catlinks",
        ".printfooter",
        ".hatnote",
        ".shortdescription",
        "#toc",
        ".toc",
        "sup.reference",
    ):
        for tag in soup.select(selector):
            tag.decompose()

    lines = [line.strip() for line in soup.get_text(separator="\n").splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    if not cleaned:
        raise ValueError("Fetched page contained no readable text.")
    return title[:160], cleaned


async def fetch_url_text(url: str) -> tuple[str, str]:
    """Safely download a URL with redirect validation and extract readable text."""
    current_url = validate_url(url)
    headers = {
        "User-Agent": "AIKnowledgeInbox/0.1 (https://github.com/Sharada1809/ai-knowledge-inbox) httpx/0.29",
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
    }

    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=REQUEST_TIMEOUT_SEC) as client:
            for _ in range(MAX_REDIRECTS + 1):
                validate_url(current_url)
                async with client.stream("GET", current_url, headers=headers) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise ValueError("Redirect response missing Location header.")
                        current_url = urljoin(current_url, location)
                        continue

                    response.raise_for_status()
                    raw_ct = response.headers.get("content-type", "text/html")
                    content_type = raw_ct.split(";")[0].strip().lower()
                    if content_type not in ALLOWED_CONTENT_TYPES:
                        raise ValueError(f"Unsupported content type: {content_type}")

                    chunks: list[bytes] = []
                    total_bytes = 0
                    async for part in response.aiter_bytes():
                        total_bytes += len(part)
                        if total_bytes > MAX_DOWNLOAD_BYTES:
                            raise ValueError("Downloaded page exceeds 2 MB limit.")
                        chunks.append(part)

                    raw_bytes = b"".join(chunks)
                    fallback_title = urlsplit(current_url).netloc or current_url
                    return _extract_readable_text(raw_bytes, content_type, fallback_title)
    except httpx.TimeoutException as exc:
        raise ValueError("Timed out while fetching the URL.") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code == 403:
            raise ValueError("The website blocked access (HTTP 403).") from exc
        if code == 404:
            raise ValueError("Page not found (HTTP 404).") from exc
        raise ValueError(f"Failed to fetch URL (HTTP {code}).") from exc
    except httpx.RequestError as exc:
        raise ValueError("Could not connect to the URL.") from exc

    raise ValueError("Too many redirects while fetching URL.")

