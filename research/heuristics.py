"""Deterministic fallbacks: ticker detection and default research angles."""

from __future__ import annotations

import re

from .models import Intent, IntentKind

_EXPLICIT_TICKER_RE = re.compile(
    r"(?i)\b(?:ticker|stock|equity|shares?)\s*(?:symbol|of|for)?\s*[:=\-]?\s*\$?([A-Za-z]{1,5})\b"
)
_TRAILING_TICKER_RE = re.compile(
    r"(?i)^\$?([A-Za-z]{1,5})\s+(?:stock|stocks|share|shares|equity|ticker|quote|price)$"
)
_BARE_RE = re.compile(r"^\$?([A-Za-z]{1,5})(?:[.\-][A-Za-z]{1,2})?$")

#: Tokens that look like tickers but are almost always words in a query.
_STOPWORDS = {
    "A",
    "AN",
    "AND",
    "ARE",
    "AI",
    "ALL",
    "API",
    "AT",
    "BE",
    "BEST",
    "BUY",
    "BY",
    "CEO",
    "CFO",
    "CHAT",
    "COST",
    "DATA",
    "DO",
    "ETF",
    "FOR",
    "GDP",
    "GO",
    "HELP",
    "HI",
    "HOW",
    "IN",
    "IPO",
    "IS",
    "IT",
    "ME",
    "MY",
    "NEW",
    "NEWS",
    "NOT",
    "NOW",
    "OF",
    "OK",
    "ON",
    "OR",
    "PRICE",
    "QUERY",
    "RATE",
    "SELL",
    "SO",
    "SQL",
    "STOCK",
    "TEST",
    "THE",
    "TO",
    "UK",
    "UP",
    "US",
    "USA",
    "VS",
    "WHY",
    "WITH",
}


def normalise_query(query: str) -> str:
    return re.sub(r"\s+", " ", query or "").strip()


def looks_like_ticker(query: str) -> str | None:
    """Return an uppercase ticker when the input is *unambiguously* one.

    Only used when the LLM intent step is unavailable, so it is deliberately
    conservative: bare all-caps tokens (``NVDA``, ``$BRK.B``) and explicit
    "NVDA stock"/"ticker: NVDA" phrasing qualify; ordinary words do not.
    """
    text = normalise_query(query)
    if not text:
        return None

    bare = _BARE_RE.match(text)
    if bare:
        token = bare.group(0).lstrip("$").upper()
        if token not in _STOPWORDS and (text.isupper() or text.startswith("$")):
            return token

    trailing = _TRAILING_TICKER_RE.match(text)
    if trailing:
        token = trailing.group(1).upper()
        if token not in _STOPWORDS and len(token) >= 2:
            return token

    explicit = _EXPLICIT_TICKER_RE.search(text)
    if explicit:
        candidate = explicit.group(1)
        if candidate.isupper() or candidate.upper() not in _STOPWORDS:
            token = candidate.upper()
            if token not in _STOPWORDS and len(token) >= 2:
                return token
    return None


def guess_intent(query: str) -> Intent:
    """Best-effort intent without an LLM (also the safety net on API errors)."""
    text = normalise_query(query)
    ticker = looks_like_ticker(text)
    if ticker:
        return Intent(
            kind=IntentKind.TICKER,
            normalized_query=f"Research the company behind the {ticker} ticker",
            ticker=ticker,
            company=None,
            search_query=f"{ticker} company stock news financials",
            rationale="Heuristic: input looked like a ticker symbol.",
        )
    return Intent(
        kind=IntentKind.QUERY,
        normalized_query=text,
        search_query=text,
        rationale="Heuristic: treated as a free-text research question.",
    )
