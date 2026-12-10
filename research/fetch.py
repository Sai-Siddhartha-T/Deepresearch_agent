"""Fetch and extract readable text from result pages and PDFs.

HTML extraction uses ``BeautifulSoup`` to remove page chrome, then selects the
best readable text from ``trafilatura`` and ``lxml``. Primary-source filings
are often PDFs, so PDF text is extracted with ``pypdf`` instead of being skipped.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .page_text import _html_to_text as _html_to_text
from .page_text import _page_metadata as _page_metadata
from .privacy import PrivacyUnavailable, redact, url_contains_private_data
from .search import normalise_url

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 DeepResearchAgent/1.1 "
    "(public document reader)"
)
_PDF_MAGIC = b"%PDF"
_BINARY_EXTENSIONS = (".zip", ".xlsx", ".xls", ".doc", ".docx", ".ppt", ".pptx", ".png", ".jpg", ".jpeg")


@dataclass(slots=True)
class FetchResult:
    url: str
    status: int = 0
    text: str = ""
    title: str = ""
    error: str | None = None
    truncated: bool = False
    published_at: str | None = None
    _extra: dict = field(default_factory=dict)


class PageFetcher:
    """Concurrent page fetcher with a per-URL cache."""

    def __init__(
        self,
        *,
        timeout: float = 15.0,
        max_bytes: int = 3_000_000,
        pdf_max_bytes: int = 10_000_000,
        max_chars: int = 6000,
        max_concurrency: int = 6,
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.pdf_max_bytes = pdf_max_bytes
        self.max_chars = max_chars
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._cache: dict[str, FetchResult] = {}
        self._inflight: dict[str, asyncio.Future[FetchResult]] = {}
        self._lock = asyncio.Lock()
        self._client: httpx.AsyncClient | None = None
        self._client_lock = asyncio.Lock()
        self.requests = 0
        self.pdfs = 0

    async def __aenter__(self) -> PageFetcher:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    async def _get_client(self) -> httpx.AsyncClient:
        async with self._client_lock:
            if self._client is None:
                self._client = httpx.AsyncClient(
                    timeout=httpx.Timeout(self.timeout),
                    follow_redirects=False,
                    trust_env=False,
                    limits=httpx.Limits(max_keepalive_connections=0),
                    headers={
                        "User-Agent": _USER_AGENT,
                        "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9,*/*;q=0.5",
                        "Accept-Language": "en-US,en;q=0.8",
                    },
                )
            return self._client

    async def fetch(self, url: str) -> FetchResult:
        key = normalise_url(url) or url
        async with self._lock:
            if key in self._cache:
                return self._cache[key]
            pending = self._inflight.get(key)
            owner = pending is None
            if owner:
                pending = asyncio.get_running_loop().create_future()
                self._inflight[key] = pending

        if not owner:
            return await asyncio.shield(pending)

        assert pending is not None
        try:
            async with self._semaphore:
                async with asyncio.timeout(self.timeout):
                    result = await self._fetch_uncached(url)
        except (PrivacyUnavailable, asyncio.CancelledError):
            async with self._lock:
                self._inflight.pop(key, None)
                pending.cancel()
            raise
        except Exception as exc:
            result = FetchResult(url="", error=type(exc).__name__)
        self._cache[key] = result
        async with self._lock:
            self._inflight.pop(key, None)
            pending.set_result(result)
        return result

    async def fetch_many(self, urls: list[str]) -> dict[str, FetchResult]:
        results = await asyncio.gather(*(self.fetch(url) for url in urls))
        return {url: result for url, result in zip(urls, results, strict=False)}

    @asynccontextmanager
    async def _public_response(self, raw_url):
        """Validate each hop and pin its TCP connection to a validated address."""
        client = await self._get_client()
        current = httpx.URL(raw_url)
        for _ in range(5):
            host = current.raw_host.decode("ascii")
            port = current.port or (443 if current.scheme == "https" else 80)
            if (current.scheme not in {"https", "http"} or current.userinfo or
                    port not in {80, 443} or not host or url_contains_private_data(str(current))):
                raise ValueError("Disallowed source URL")
            allowed = [d.strip().lower() for d in os.getenv("FIELDNOTE_WEB_DOMAINS", "").split(",") if d.strip()]
            if allowed and not any(host == d or host.endswith("." + d) for d in allowed):
                raise ValueError("Disallowed source domain")
            records = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(r[4][0]) for r in records]
            if not addresses or any(not a.is_global or a.is_multicast for a in addresses):
                raise ValueError("Disallowed source destination")
            # Preserve TLS verification of the original name while avoiding a second DNS lookup.
            endpoint = current.copy_with(host=str(addresses[0]))
            request = client.build_request("GET", endpoint, headers={"Host": current.netloc.decode("ascii")},
                                           extensions={"sni_hostname": host})
            request.headers.pop("cookie", None)
            response = await client.send(request, stream=True)
            try:
                if response.has_redirect_location:
                    current = current.join(response.headers["location"])
                    continue
                yield response, str(current)
                return
            finally:
                await response.aclose()
        raise ValueError("Source redirect limit exceeded")

    async def _fetch_uncached(self, url: str) -> FetchResult:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return FetchResult(url=url, error="unsupported scheme")
        lowered_path = parsed.path.lower()
        if lowered_path.endswith(_BINARY_EXTENSIONS):
            return FetchResult(url=url, error="skipped binary document")

        self.requests += 1
        async with self._public_response(url) as (response, final_url):
            status = response.status_code
            content_type = response.headers.get("content-type", "").lower()
            if status >= 400:
                return FetchResult(url=final_url, status=status, error=f"HTTP {status}")

            is_pdf = "application/pdf" in content_type or lowered_path.endswith(".pdf")
            text_like = any(
                kind in content_type
                for kind in ("text/html", "application/xhtml", "text/plain", "application/xml", "text/xml")
            )
            if content_type and not is_pdf and not text_like:
                return FetchResult(
                    url=final_url, status=status, error=f"unsupported content-type {content_type}"
                )

            limit = self.pdf_max_bytes if is_pdf else self.max_bytes
            chunks: list[bytes] = []
            size = 0
            truncated = False
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > limit:
                    chunks.append(chunk[: max(0, limit - (size - len(chunk)))])
                    truncated = True
                    break
                chunks.append(chunk)
            body = b"".join(chunks)

        pdf = is_pdf or body.startswith(_PDF_MAGIC)
        if pdf:
            self.pdfs += 1
        task = await asyncio.to_thread(
            subprocess.run, [sys.executable, str(Path(__file__).with_name("page_text.py")),
                             "pdf" if pdf else "html", response.encoding or "utf-8"],
            input=body, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=self.timeout,
        )
        if task.returncode:
            return FetchResult(url=final_url, status=status, error="Source parsing failed")
        text, title, published = json.loads(task.stdout)
        if not text:
            return FetchResult(url=final_url, status=status, error="No readable source text")
        safe = redact(text)
        return FetchResult(
            url=final_url, status=status, text=safe[:self.max_chars], title=redact(title),
            published_at=published, truncated=truncated or len(safe) > self.max_chars,
        )
