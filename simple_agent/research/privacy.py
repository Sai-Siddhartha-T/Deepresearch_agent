"""Local, deterministic privacy policy shared by ingestion and provider boundaries."""

from __future__ import annotations

import json
import logging
import os
import re
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from urllib.parse import unquote

from pydantic import BaseModel


class PrivacyUnavailable(RuntimeError):
    """A configured policy could not be applied. External calls must stop."""


def protect_service_logs():
    """Drop third-party request bodies, targets and exception details before formatting."""
    previous = logging.getLogRecordFactory()
    if getattr(previous, "_fieldnote_safe", False):
        return

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        network = record.name.split(".")[0] in {
            "httpx", "httpcore", "httpcore_http", "ddgs", "primp", "google", "pydantic_ai",
            "pypdf", "trafilatura", "multipart", "python_multipart", "langgraph", "langsmith",
        }
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            record.args = ("local", "HTTP", "/", "1.1", record.args[4])
        elif network or record.exc_info and record.name == "uvicorn.error":
            record.msg = "Service request event"
            record.args = ()
            record.exc_info = record.exc_text = record.stack_info = None
        return record

    factory._fieldnote_safe = True
    logging.setLogRecordFactory(factory)


# Ordered so loosely formatted phone numbers cannot partially mask credentials.
_SECRET_PATTERNS = [
    (
        "SECRET",
        r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|\Z)",
    ),
    (
        "SECRET",
        r"\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{12,}|AIza[\w-]{25,}|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|AKIA[A-Z0-9]{16}|xox[baprs]-[\w-]{12,})\b",
    ),
    ("SECRET", r"""(?i)\b(?:authorization\s*:\s*(?:bearer|basic)|bearer)\s+[^\s,;"'<>]+"""),
    ("SECRET", r"""(?i)\b(?:password|passwd|api[_-]?key|access[_-]?token|secret)\s*["']?\s*[:=]\s*(?:"[^"\r\n]*"|'[^'\r\n]*')"""),
    (
        "SECRET",
        r"""(?i)\b(?:[\w-]*api[_-]?key|[\w-]*access[_-]?token|[\w-]*secret|password|passwd|signature|token)\s*["']?\s*[:=]\s*["']?[^\s"',;&<>]+""",
    ),
    ("SECRET", r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/@]+:[^\s/@]+@"),
    ("SECRET", r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
]
_PII_PATTERNS = [
    ("EMAIL", r"(?i)(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("PAYMENT", r"(?<![\w-])(?:\d[ -]?){12,18}\d(?![\w-])"),
    (
        "NATIONAL_ID",
        r"(?<!\w)\d{3}-\d{2}-\d{4}(?!\w)|\b[A-Z]{5}\d{4}[A-Z]\b|(?<!\w)\d{4} \d{4} \d{4}(?!\w)",
    ),
    ("PHONE", r"(?<![\w-])(?:\+?\d{1,3}[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?![\w-])"),
    ("IDENTIFIER", r"(?<![\w-])\d{9,12}(?![\w-])"),
]
_RECOGNIZERS = [(kind, re.compile(pattern)) for kind, pattern in (*_SECRET_PATTERNS, *_PII_PATTERNS)]
_counts: ContextVar[Counter | None] = ContextVar("privacy_counts", default=None)


@contextmanager
def guardrail_counts():
    counts = Counter()
    token = _counts.set(counts)
    try:
        yield counts
    finally:
        _counts.reset(token)


@lru_cache(maxsize=4)
def _extra_recognizers(config):
    try:
        catalogue = json.loads(config)
        if not isinstance(catalogue, dict) or len(catalogue) > 32:
            raise ValueError
        patterns = []
        for label, terms in catalogue.items():
            if not re.fullmatch(r"[A-Z_]{2,32}", label) or not isinstance(terms, list):
                raise ValueError
            if len(terms) > 256 or not all(isinstance(t, str) and 2 <= len(t) <= 256 for t in terms):
                raise ValueError
            if terms:
                patterns.append(
                    (
                        label,
                        re.compile(
                            "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)),
                            re.I,
                        ),
                    )
                )
        return patterns
    except (TypeError, ValueError):
        raise PrivacyUnavailable("Local privacy recognizer configuration is invalid.") from None


def redact(text: str) -> str:
    extra = _extra_recognizers(os.environ.get("FIELDNOTE_PRIVATE_TERMS", "{}"))
    counts = _counts.get()
    for env_key in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        configured = os.getenv(env_key)
        if configured and len(configured) >= 8 and configured in text:
            if counts is not None:
                counts["SECRET"] += text.count(configured)
            text = text.replace(configured, "[REDACTED_SECRET]")
    for label, recognizer in (*_RECOGNIZERS, *extra):
        text, matched = recognizer.subn(f"[REDACTED_{label}]", text)
        if counts is not None and matched:
            counts[label] += matched
    return text


def sanitize(value):
    """Sanitize JSON-shaped data, including user-defined keys and model output."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {sanitize(k): sanitize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, tuple):
        return tuple(sanitize(v) for v in value)
    if isinstance(value, BaseModel):
        data = {name: sanitize(getattr(value, name)) for name in type(value).model_fields}
        return type(value).model_validate(data)
    return value


def url_contains_private_data(url: str) -> bool:
    for _ in range(3):
        if redact(url) != url:
            return True
        decoded = unquote(url)
        if decoded == url:
            return False
        url = decoded
    return True
