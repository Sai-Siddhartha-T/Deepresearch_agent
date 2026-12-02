"""Typed data model for a research run.

The LLM steps return the ``*Draft`` models; the pipeline validates them
against the collected sources and produces the final (trusted) models.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class IntentKind(StrEnum):
    TICKER = "ticker"
    QUERY = "query"


class SourceTier(StrEnum):
    PRIMARY = "primary"
    REPUTABLE = "reputable"
    OTHER = "other"


class Intent(BaseModel):
    """What the user is asking about."""

    kind: IntentKind
    normalized_query: str
    ticker: str | None = None
    company: str | None = None
    sector: str | None = None
    context: list[str] = Field(default_factory=list)
    search_query: str = ""
    rationale: str = ""

    @property
    def subject(self) -> str:
        if self.company and self.ticker:
            return f"{self.company} ({self.ticker})"
        return self.company or self.ticker or self.normalized_query


class ResearchAngle(BaseModel):
    """One non-overlapping research thread."""

    title: str
    query: str
    focus: str = ""
    source_preference: Literal["primary", "news", "analysis"] = "analysis"


class ResearchPlan(BaseModel):
    angles: list[ResearchAngle] = Field(default_factory=list)


class Source(BaseModel):
    """A web source, registered once per run with a stable ``id``."""

    id: str
    title: str
    url: str
    domain: str = ""
    snippet: str = ""
    tier: SourceTier = SourceTier.OTHER
    fetched: bool = False
    fetch_status: str = "not fetched"
    content_chars: int = 0
    content: str = Field(default="", exclude=True)
    excerpt: str = ""
    published_at: str | None = None

    def prompt_block(self, max_chars: int = 6000) -> str:
        head = (
            f"[{self.id}] {self.title} ({self.url})\n"
            f"tier={self.tier.value} fetched={self.fetched} status={self.fetch_status}\n"
        )
        if self.snippet:
            head += f"Snippet: {self.snippet[:600]}\n"
        if self.content:
            head += f"Content: {self.content[:max_chars]}\n"
        return head


class Evidence(BaseModel):
    """A single claim, plus the sources that support it."""

    claim: str
    source_ids: list[str] = Field(default_factory=list)
    quote: str | None = None
    confidence: Literal["high", "medium", "low"] = "medium"
    verified: bool = False
    note: str | None = None


class SectionDraft(BaseModel):
    """LLM output for one research angle."""

    summary: str
    evidence: list[Evidence] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class Section(BaseModel):
    """Validated section: every cited id exists in the run's source registry."""

    index: int
    title: str
    query: str
    summary: str
    evidence: list[Evidence] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class KeyPoint(BaseModel):
    """A cross-section takeaway with citations (no quote required)."""

    point: str
    source_ids: list[str] = Field(default_factory=list)


class Risk(BaseModel):
    risk: str
    source_ids: list[str] = Field(default_factory=list)


class Conflict(BaseModel):
    topic: str
    detail: str
    source_ids: list[str] = Field(default_factory=list)


class SynthesisDraft(BaseModel):
    """LLM output for the cross-section synthesis."""

    executive_summary: str
    key_takeaways: list[KeyPoint] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    watch_next: list[str] = Field(default_factory=list)


class ResearchStats(BaseModel):
    searches: int = 0
    retry_count: int = 0
    model_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    sources: int = 0
    sources_fetched: int = 0
    claims: int = 0
    claims_verified: int = 0
    claims_dropped: int = 0
    elapsed_seconds: float = 0.0


class ResearchReport(BaseModel):
    query: str
    intent: Intent
    angles: list[ResearchAngle] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    executive_summary: str = ""
    key_takeaways: list[KeyPoint] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    watch_next: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    stats: ResearchStats = Field(default_factory=ResearchStats)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def source_map(self) -> dict[str, Source]:
        return {source.id: source for source in self.sources}
