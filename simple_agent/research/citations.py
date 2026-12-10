"""Citation validation: keep only claims that point at collected sources."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from .models import Evidence, Source

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^a-z0-9 ]+")


def match_text(value: str) -> str:
    return _WS_RE.sub(" ", _PUNCT_RE.sub(" ", value.lower())).strip()


def _similar_claim(a: str, b: str) -> bool:
    left, right = match_text(a)[:180], match_text(b)[:180]
    if not left or not right:
        return False
    if re.findall(r"\d+(?:\.\d+)?", a) != re.findall(r"\d+(?:\.\d+)?", b):
        return False
    if left == right:
        return True
    return SequenceMatcher(None, left, right, autojunk=False).ratio() >= 0.9


def validate_evidence(
    items: list[Evidence],
    allowed_ids: set[str],
    sources_by_id: dict[str, Source],
    *,
    label: str = "section",
) -> tuple[list[Evidence], list[str]]:
    """Drop uncited/hallucinated claims and flag unverifiable quotes.

    Returns ``(kept_evidence, warnings)``. Claims that cite only unknown ids
    are removed: the report must never present an unsupported statement as
    sourced. Quotes that cannot be found verbatim in the cited page keep the
    claim but are marked ``verified=False`` and carry a note.
    """
    kept: list[Evidence] = []
    warnings: list[str] = []
    dropped = 0
    for item in items:
        claim = item.claim.strip()
        if not claim:
            continue
        valid_ids: list[str] = []
        for source_id in item.source_ids:
            clean = source_id.strip().strip("[]")
            if clean in allowed_ids and clean in sources_by_id and clean not in valid_ids:
                valid_ids.append(clean)
        if not valid_ids:
            dropped += 1
            warnings.append(f"{label}: dropped uncited claim: {claim[:140]}")
            continue
        if any(_similar_claim(claim, prior.claim) for prior in kept):
            continue

        cited_sources = [sources_by_id[i] for i in valid_ids]
        note = item.note
        verified = item.verified
        if item.quote:
            matching = [s.id for s in cited_sources if item.quote in s.content or item.quote in s.snippet]
            if matching and item.quote.strip():
                valid_ids = matching
                verified = True
            else:
                verified = False
                note = "quote not found verbatim in cited source"
                warnings.append(f"{label}: unverified quote in claim: {claim[:120]}")
        else:
            verified = False
            note = note or "no verbatim quote supplied"

        kept.append(
            item.model_copy(
                update={
                    "source_ids": valid_ids,
                    "verified": verified,
                    "note": note,
                    "confidence": item.confidence if verified else _downgrade(item.confidence),
                }
            )
        )
    if dropped:
        warnings.append(f"{label}: {dropped} claim(s) removed because they cited no valid source")
    return kept, warnings


def _downgrade(confidence: str) -> str:
    return {"high": "medium", "medium": "low", "low": "low"}.get(confidence, "low")


def keep_valid_ids(ids: list[str], allowed_ids: set[str]) -> list[str]:
    return [i.strip().strip("[]") for i in ids if i.strip().strip("[]") in allowed_ids]
