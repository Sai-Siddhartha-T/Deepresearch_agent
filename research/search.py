"""DuckDuckGo search client used for discovery and deep dives.

The ``ddgs`` package talks to DuckDuckGo's HTML endpoints. Those endpoints
throttle aggressively, so this wrapper:

* serialises calls with a minimum interval and jitter,
* rotates through the ``lite`` and ``yahoo`` backends,
* retries with exponential backoff,
* normalises results and strips DuckDuckGo redirect links and ads.
"""

from __future__ import annotations

import asyncio
import hashlib
import random
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlparse

from .diagnostics import record
from .models import ResearchAngle, SourceTier
from .privacy import redact, url_contains_private_data

_WHITESPACE_RE = re.compile(r"\s+")
_TAG_RE = re.compile(r"<[^>]+>")
_NAVIGATION_RE = re.compile(
    r"(?:/browse/|/search/|/sec-filings/|/financial-reports/|default\.aspx|\?cik=|/edgar/browse)",
    re.IGNORECASE,
)
_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "ref",
    "ref_src",
    "srsltid",
}

#: Domains we treat as primary sources for financial/company research.
PRIMARY_DOMAINS = (
    "sec.gov",
    "investor.",
    ".gov",
    ".gov.uk",
    "europa.eu",
    "imf.org",
    "worldbank.org",
    "oecd.org",
    "who.int",
    "federalreserve.gov",
    "ecb.europa.eu",
    "q4cdn.com",
    "s201.q4cdn.com",
)

#: Reputable outlets judged safe to cite for news and market context.
REPUTABLE_DOMAINS = (
    "reuters.com",
    "apnews.com",
    "bloomberg.com",
    "ft.com",
    "wsj.com",
    "cnbc.com",
    "bbc.com",
    "bbc.co.uk",
    "nytimes.com",
    "economist.com",
    "theguardian.com",
    "nikkei.com",
    "barrons.com",
    "marketwatch.com",
    "morningstar.com",
    "spglobal.com",
    "statista.com",
    "nature.com",
    "science.org",
    "arxiv.org",
    "nih.gov",
    "iea.org",
    "mckinsey.com",
    "gartner.com",
    "idc.com",
)

#: Aggregators / content farms: allowed, but ranked below the above.
LOW_VALUE_DOMAINS = (
    "pinterest.",
    "quora.com",
    "reddit.com",
    "facebook.com",
    "x.com",
    "twitter.com",
    "linkedin.com",
    "youtube.com",
    "tiktok.com",
    "instagram.com",
)


@dataclass(slots=True)
class SearchHit:
    title: str
    url: str
    snippet: str = ""
    position: int = 0

    @property
    def domain(self) -> str:
        return domain_of(self.url)


def domain_of(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
    except ValueError:
        return ""
    host = host.removeprefix("www.")
    return host


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = _TAG_RE.sub(" ", value)
    text = text.replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')
    return _WHITESPACE_RE.sub(" ", text).strip()


def _decode_duckduckgo_redirect(url: str) -> str:
    """Turn ``//duckduckgo.com/l/?uddg=<target>`` into the target URL."""
    if "duckduckgo.com/l/" not in url and "duckduckgo.com/y.js" not in url:
        return url
    parsed = urlparse(url if url.startswith("http") else f"https:{url}")
    target = parse_qs(parsed.query).get("uddg")
    if target:
        return unquote(target[0])
    return ""


def normalise_url(url: str) -> str:
    """Canonical form used for de-duplication (not for display)."""
    url = _decode_duckduckgo_redirect(clean_text(url))
    if not url:
        return ""
    if url.startswith("//"):
        url = f"https:{url}"
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    host = parsed.netloc.lower()
    host = host.removeprefix("www.")
    path = parsed.path.rstrip("/") or "/"
    return f"{host}{path}?{parsed.query}" if parsed.query else f"{host}{path}"


def canonical_url(url: str) -> str:
    """Human-facing URL with tracking parameters removed."""
    url = _decode_duckduckgo_redirect(url)
    if url.startswith("//"):
        url = f"https:{url}"
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    query_pairs = [
        pair
        for pair in parsed.query.split("&")
        if pair and pair.split("=", 1)[0].lower() not in _TRACKING_PARAMS
    ]
    query = "&".join(query_pairs)
    path = parsed.path or "/"
    return parsed._replace(query=query, fragment="", path=path).geturl()


def _matches(domain: str, needles: tuple[str, ...]) -> bool:
    return any(needle in domain for needle in needles)


def source_tier(url: str) -> SourceTier:
    domain = domain_of(url)
    if _matches(domain, PRIMARY_DOMAINS):
        return SourceTier.PRIMARY
    if _matches(domain, REPUTABLE_DOMAINS):
        return SourceTier.REPUTABLE
    return SourceTier.OTHER


def _tier_score(tier: SourceTier) -> int:
    return {SourceTier.PRIMARY: 30, SourceTier.REPUTABLE: 18, SourceTier.OTHER: 0}[tier]


def rank_hits(hits: list[SearchHit], preference: str = "analysis") -> list[SearchHit]:
    """Boost primary/reputable domains and demote social/aggregator links.

    ``preference`` nudges the ranking: a ``primary`` angle scores official
    documents much higher than a general ``analysis`` angle does.
    """
    seen: set[str] = set()
    deduped: list[SearchHit] = []
    for hit in hits:
        key = normalise_url(hit.url)
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(hit)

    def score(hit: SearchHit) -> tuple[int, int]:
        domain = hit.domain
        tier = source_tier(hit.url)
        value = _tier_score(tier)
        if preference == "primary" and tier is SourceTier.PRIMARY:
            value += 40
        if _matches(domain, LOW_VALUE_DOMAINS):
            value -= 25
        if _NAVIGATION_RE.search(hit.url):
            # Filing indexes and site search shells rarely contain the numbers.
            value -= 14
        # Earlier results are usually more relevant.
        value -= hit.position
        return (-value, hit.position)

    return sorted(deduped, key=score)


class DuckDuckGoSearch:
    """Async, rate-limited DuckDuckGo search client."""

    def __init__(
        self,
        *,
        max_results: int = 6,
        region: str = "us-en",
        safesearch: str = "moderate",
        backends: tuple[str, ...] = ("lite", "yahoo", "html"),
        retries: int = 2,
        min_interval: float = 1.0,
        timeout: float = 20.0,
    ) -> None:
        self.max_results = max_results
        self.region = region
        self.safesearch = safesearch
        self.backends = backends
        self.retries = retries
        self.min_interval = min_interval
        self.timeout = timeout
        self.calls = 0
        self.retry_count = 0
        self.errors: list[str] = []
        self._lock = asyncio.Lock()
        self._last_call = 0.0

    async def search_snippets(
        self, query: str, *, max_results: int | None = None
    ) -> list[SearchHit]:
        """Return normalised hits without tier ranking (the raw discovery view)."""
        query = redact(clean_text(query))[:1000]
        if not query:
            return []
        limit = max_results or self.max_results
        raw = await self._raw_search(query, limit)
        return self._normalise(raw, limit)

    async def search(
        self, query: str, *, max_results: int | None = None, preference: str = "analysis"
    ) -> list[SearchHit]:
        hits = await self.search_snippets(query, max_results=max_results)
        return rank_hits(hits, preference=preference)

    async def _throttled_call(self, query: str, limit: int, backend: str) -> list[dict]:
        async with self._lock:
            wait = self.min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait + random.uniform(0, 0.4))
            self.calls += 1
            record("searches")
            try:
                return await asyncio.to_thread(self._call_sync, query, limit, backend)
            finally:
                self._last_call = time.monotonic()

    def _call_sync(self, query: str, limit: int, backend: str) -> list[dict]:
        # ``ddgs`` is the maintained successor to ``duckduckgo_search``. The old
        # package is still importable (and installed) but its default backend
        # now returns unrelated advertising pages, so it must not be used.
        from ddgs import DDGS

        client = DDGS(timeout=self.timeout)
        kwargs = {
            "region": self.region,
            "safesearch": self.safesearch,
            "max_results": limit,
            "backend": backend,
        }
        try:
            return list(client.text(query, **kwargs))
        except TypeError:
            # Older/newer ddgs builds may not accept every keyword.
            kwargs.pop("safesearch", None)
            kwargs.pop("region", None)
            return list(client.text(query, **kwargs))

    async def _raw_search(self, query: str, limit: int) -> list[dict]:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            if attempt:
                self.retry_count += 1
                record("retry_count")
            for backend in self.backends:
                try:
                    results = await self._throttled_call(query, limit, backend)
                except Exception as exc:  # noqa: BLE001 - third-party errors vary
                    last_error = exc
                    message = f"{backend}: {type(exc).__name__}"
                    if message not in self.errors:
                        self.errors.append(message)
                    continue
                if results:
                    return results
                last_error = RuntimeError("no results")
            if attempt < self.retries:
                await asyncio.sleep(1.5 * (attempt + 1) + random.uniform(0, 1.0))
        self.errors.append(f"search exhausted retries ({type(last_error).__name__})")
        return []

    def _normalise(self, raw: list[dict], limit: int) -> list[SearchHit]:
        hits: list[SearchHit] = []
        seen: set[str] = set()
        for index, item in enumerate(raw):
            url = canonical_url(str(item.get("href") or item.get("url") or ""))
            if not url or url_contains_private_data(url):
                continue
            key = normalise_url(url)
            if key in seen:
                continue
            seen.add(key)
            title = redact(clean_text(item.get("title"))) or domain_of(url)
            snippet = redact(clean_text(item.get("body") or item.get("snippet") or ""))
            hits.append(SearchHit(title=title, url=url, snippet=snippet, position=index))
            if len(hits) >= limit:
                break
        return hits


def angle_for(url: str) -> str:
    """Small helper used in logs: short, stable identifier for a URL."""
    return hashlib.sha1(normalise_url(url).encode("utf-8")).hexdigest()[:8]


def default_angles(intent) -> list[ResearchAngle]:
    """Deterministic fallback plan used when the planner LLM fails."""
    from .models import IntentKind

    subject = intent.company or intent.ticker or intent.normalized_query
    if intent.kind is IntentKind.TICKER:
        ticker = intent.ticker or subject
        return [
            ResearchAngle(
                title="Business model and SWOT",
                query=f"{subject} {ticker} SWOT analysis business segments",
                focus="Strengths, weaknesses, opportunities, threats; revenue mix.",
                source_preference="analysis",
            ),
            ResearchAngle(
                title="Stock performance, last 12 months",
                query=f"{ticker} stock price performance last 12 months vs peers",
                focus="Return, drawdown, valuation multiples, analyst targets.",
                source_preference="news",
            ),
            ResearchAngle(
                title="Competition and market position",
                query=f"{subject} competitors market share positioning",
                focus="Market share, moat, competitive threats.",
                source_preference="analysis",
            ),
            ResearchAngle(
                title="Latest results and guidance",
                query=f"{subject} latest quarterly results guidance earnings",
                focus="Revenue, EPS, margins, guidance, segment growth.",
                source_preference="primary",
            ),
        ]
    return [
        ResearchAngle(
            title="Overview and definition",
            query=f"{subject} overview explained",
            focus="Definitions, scope, key actors.",
            source_preference="analysis",
        ),
        ResearchAngle(
            title="Latest developments",
            query=f"{subject} latest news developments",
            focus="Recent events, dates, figures.",
            source_preference="news",
        ),
        ResearchAngle(
            title="Evidence and data",
            query=f"{subject} data statistics report",
            focus="Quantitative evidence from primary sources.",
            source_preference="primary",
        ),
        ResearchAngle(
            title="Risks and criticism",
            query=f"{subject} risks challenges criticism",
            focus="Known risks, limitations, disagreements.",
            source_preference="analysis",
        ),
    ]
