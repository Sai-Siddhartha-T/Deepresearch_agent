"""The multi-step deep research pipeline.

    query
      -> intent (ticker vs free text, entity resolution)
      -> discovery DuckDuckGo search
      -> 3-4 non-overlapping research angles
      -> one DuckDuckGo search per angle, run in parallel
      -> page fetch + text extraction per angle
      -> per-angle findings with source-id citations (validated)
      -> cross-section synthesis
      -> Markdown / JSON report

The pipeline is deterministic in structure and fully dependency-injected so it
can run end-to-end in tests without network or model access.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .citations import keep_valid_ids, validate_evidence
from .config import Settings
from .fetch import PageFetcher
from .heuristics import guess_intent
from .llm import ResearchLLM
from .models import (
    Intent,
    IntentKind,
    KeyPoint,
    ResearchAngle,
    ResearchPlan,
    ResearchReport,
    ResearchStats,
    Risk,
    Section,
    SectionDraft,
    Source,
    SourceTier,
    SynthesisDraft,
)
from .privacy import redact, sanitize
from .search import (
    DuckDuckGoSearch,
    SearchHit,
    default_angles,
    normalise_url,
    source_tier,
)

ProgressFn = Callable[[str], None]

_TIER_ORDER = {SourceTier.PRIMARY: 0, SourceTier.REPUTABLE: 1, SourceTier.OTHER: 2}
_PRIMARY_MARKERS = ("sec.gov", "10-k", "10-q", "filing", "investor relations", "earnings release", "annual report")


@dataclass(slots=True)
class _DiveResult:
    section: Section
    warnings: list[str] = field(default_factory=list)
    searches: int = 0


class ResearchPipeline:
    """Runs one research request and returns a validated report."""

    def __init__(
        self,
        *,
        llm: ResearchLLM | None = None,
        searcher: DuckDuckGoSearch | None = None,
        fetcher: PageFetcher | None = None,
        settings: Settings | None = None,
        progress: ProgressFn | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.llm = llm or ResearchLLM(self.settings)
        self.searcher = searcher or DuckDuckGoSearch(
            max_results=self.settings.results_per_angle,
            min_interval=self.settings.search_min_interval,
            timeout=self.settings.search_timeout,
        )
        self.fetcher = fetcher or PageFetcher(
            timeout=self.settings.page_timeout,
            max_chars=self.settings.max_content_chars,
            max_concurrency=self.settings.fetch_concurrency,
        )
        self.progress = progress
        self._sources: dict[str, Source] = {}
        self._by_key: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._warnings: list[str] = []
        self._dropped_claims = 0

    # ------------------------------------------------------------------ utils
    def _emit(self, message: str) -> None:
        if self.progress is not None:
            try:
                self.progress(redact(message))
            except Exception:  # noqa: BLE001 - progress must never break a run
                pass

    def _warn(self, message: str) -> None:
        if message not in self._warnings:
            self._warnings.append(message)

    async def _register(self, hit: SearchHit) -> Source | None:
        key = normalise_url(hit.url)
        if not key:
            return None
        async with self._lock:
            existing_id = self._by_key.get(key)
            if existing_id:
                existing = self._sources[existing_id]
                if not existing.snippet and hit.snippet:
                    existing.snippet = hit.snippet
                if (not existing.title or len(existing.title) < 4) and hit.title:
                    existing.title = hit.title
                return existing
            source = Source(
                id=f"S{len(self._sources) + 1}",
                title=hit.title or hit.domain,
                url=hit.url,
                domain=hit.domain,
                snippet=hit.snippet,
                tier=source_tier(hit.url),
            )
            self._sources[source.id] = source
            self._by_key[key] = source.id
            return source

    def _sorted_sources(self, sources: list[Source]) -> list[Source]:
        return sorted(
            sources,
            key=lambda s: (not s.fetched, _TIER_ORDER.get(s.tier, 3)),
        )

    # ------------------------------------------------------------------- run
    async def run(self, query: str) -> ResearchReport:
        started = time.perf_counter()
        initial_calls = getattr(self.llm, "calls", 0)
        initial_retries = getattr(self.searcher, "retry_count", 0)
        initial_tokens = {key: getattr(self.llm, key, None) for key in ("input_tokens", "output_tokens")}
        self._sources = {}
        self._by_key = {}
        self._warnings = []
        self._dropped_claims = 0
        query = redact((query or "").strip())
        if len(query) > 4000:
            raise ValueError("Enter a question up to 4000 characters.")
        if not query:
            raise ValueError("Query must not be empty")

        # 1. Intent ---------------------------------------------------------
        self._emit("Detecting intent and resolving the entity...")
        intent = await self._detect_intent(query)
        self._emit(
            f"Intent: {intent.kind.value}"
            + (f" | {intent.subject}" if intent.company or intent.ticker else "")
        )

        # 2. Discovery ------------------------------------------------------
        discovery_query = intent.search_query or intent.normalized_query or query
        self._emit(f"Discovery search: {discovery_query}")
        searches_before = getattr(self.searcher, "calls", 0)
        discovery = await self.searcher.search(
            discovery_query, max_results=self.settings.discovery_results
        )
        if not discovery:
            fallback_query = intent.company or intent.ticker or intent.normalized_query
            if fallback_query and fallback_query != discovery_query:
                self._emit(f"Discovery retry: {fallback_query}")
                discovery = await self.searcher.search(
                    fallback_query, max_results=self.settings.discovery_results
                )
        if not discovery:
            self._warn("Discovery search returned no results; planning used defaults.")
        self._emit(f"Discovery: {len(discovery)} results")

        # 3. Angles ---------------------------------------------------------
        self._emit("Planning research angles...")
        plan = await self._plan(intent, discovery)
        angles = self._finalise_angles(intent, plan)
        for angle in angles:
            self._emit(f"Angle: {angle.title} -> {angle.query}")

        # 4. Parallel deep dives -------------------------------------------
        self._emit(f"Running {len(angles)} deep dives in parallel...")
        semaphore = asyncio.Semaphore(max(1, self.settings.max_parallel_angles))

        async def dive(angle: ResearchAngle) -> _DiveResult:
            async with semaphore:
                return await self._dive(intent, angle)

        dive_results = await asyncio.gather(*(dive(a) for a in angles))
        for result in dive_results:
            for warning in result.warnings:
                self._warn(warning)

        sections = [result.section for result in dive_results]
        for index, section in enumerate(sections, start=1):
            section.index = index

        # 5. Stable source numbering ---------------------------------------
        sources = self._finalise_sources(sections)
        sections = [s for s in sections]

        # 6. Synthesis ------------------------------------------------------
        self._emit("Synthesising the report...")
        synthesis = await self._synthesise(intent, sections, sources)

        allowed_ids = {source.id for source in sources}
        key_takeaways = [
            KeyPoint(point=item.point, source_ids=keep_valid_ids(item.source_ids, allowed_ids))
            for item in synthesis.key_takeaways
            if item.point.strip()
        ]
        risks = [
            Risk(risk=item.risk, source_ids=keep_valid_ids(item.source_ids, allowed_ids))
            for item in synthesis.risks
            if item.risk.strip()
        ]
        conflicts = []
        for item in synthesis.conflicts:
            ids = keep_valid_ids(item.source_ids, allowed_ids)
            conflicts.append(item.model_copy(update={"source_ids": ids}))
        conflicts = [c for c in conflicts if c.detail.strip()]

        elapsed = time.perf_counter() - started
        claims = [ev for section in sections for ev in section.evidence]
        stats = ResearchStats(
            searches=getattr(self.searcher, "calls", 0) - searches_before,
            retry_count=getattr(self.searcher, "retry_count", 0) - initial_retries,
            model_calls=getattr(self.llm, "calls", 0) - initial_calls,
            **{key: getattr(self.llm, key) - (prior or 0) for key, prior in initial_tokens.items()
               if getattr(self.llm, key, None) is not None},
            sources=len(sources),
            sources_fetched=sum(1 for s in sources if s.fetched),
            claims=len(claims),
            claims_verified=sum(1 for c in claims if c.verified),
            claims_dropped=self._count_dropped(),
            elapsed_seconds=round(elapsed, 1),
        )

        report = ResearchReport(
            query=query,
            intent=intent,
            angles=angles,
            sections=sections,
            executive_summary=synthesis.executive_summary.strip(),
            key_takeaways=key_takeaways,
            risks=risks,
            conflicts=conflicts,
            watch_next=[w for w in synthesis.watch_next if w.strip()],
            sources=sources,
            warnings=self._unique_warnings(),
            stats=stats,
            generated_at=datetime.now(UTC),
        )
        self._emit(
            f"Done: {stats.sources} sources, {stats.sources_fetched} fetched, "
            f"{stats.claims} cited claims in {stats.elapsed_seconds:.0f}s"
        )
        return sanitize(report)

    # --------------------------------------------------------------- stages
    async def _detect_intent(self, query: str) -> Intent:
        try:
            intent = await self.llm.detect_intent(query)
        except Exception as exc:  # noqa: BLE001 - degrade, never fail the run
            self._warn(f"Intent model failed ({type(exc).__name__}); used heuristics.")
            intent = guess_intent(query)
        if not intent.normalized_query:
            intent.normalized_query = query
        if not intent.search_query:
            intent.search_query = intent.normalized_query
        if intent.ticker:
            intent.ticker = intent.ticker.upper().strip().lstrip("$")
        return intent

    async def _plan(self, intent: Intent, discovery: list[SearchHit]) -> ResearchPlan:
        try:
            plan = await self.llm.plan(
                intent, discovery, num_angles=self.settings.num_angles
            )
        except Exception as exc:  # noqa: BLE001
            self._warn(f"Planner model failed ({type(exc).__name__}); used default angles.")
            return ResearchPlan(angles=default_angles(intent))
        if not plan.angles:
            self._warn("Planner returned no angles; used default angles.")
            return ResearchPlan(angles=default_angles(intent))
        return plan

    def _finalise_angles(self, intent: Intent, plan: ResearchPlan) -> list[ResearchAngle]:
        angles: list[ResearchAngle] = []
        seen: set[str] = set()
        for angle in plan.angles:
            title = (angle.title or "").strip()
            query = (angle.query or "").strip()
            if not query:
                continue
            key = query.lower()
            if key in seen:
                continue
            if intent.kind is IntentKind.TICKER and intent.company:
                lowered = query.lower()
                if intent.company.lower() not in lowered and (intent.ticker or "").lower() not in lowered:
                    query = f"{intent.company} {query}"
            seen.add(key)
            angles.append(
                ResearchAngle(
                    title=title or query[:60],
                    query=query,
                    focus=angle.focus.strip(),
                    source_preference=angle.source_preference,
                )
            )

        if len(angles) < 3:
            for fallback in default_angles(intent):
                if len(angles) >= 3:
                    break
                if fallback.query.lower() in seen:
                    continue
                seen.add(fallback.query.lower())
                angles.append(fallback)

        angles = angles[: min(6, max(3, self.settings.num_angles))]

        if intent.kind is IntentKind.TICKER and intent.ticker:
            has_primary = any(
                any(marker in f"{a.title} {a.query}".lower() for marker in _PRIMARY_MARKERS)
                for a in angles
            )
            if not has_primary:
                filing = ResearchAngle(
                    title="SEC filings and investor relations",
                    query=(
                        f"{intent.company or intent.ticker} {intent.ticker} "
                        "10-K 10-Q earnings release site:sec.gov"
                    ),
                    focus="Reported revenue, margins, guidance and risk factors.",
                    source_preference="primary",
                )
                if len(angles) < max(3, self.settings.num_angles):
                    angles.append(filing)
                else:
                    angles[-1] = filing
        return angles

    async def _dive(self, intent: Intent, angle: ResearchAngle) -> _DiveResult:
        warnings: list[str] = []
        searches_before = getattr(self.searcher, "calls", 0)
        try:
            hits = await self.searcher.search(
                angle.query,
                max_results=self.settings.results_per_angle,
                preference=angle.source_preference,
            )
        except Exception as exc:  # noqa: BLE001
            hits = []
            warnings.append(f"'{angle.title}': search failed ({type(exc).__name__})")

        if not hits:
            retry_query = f"{intent.subject} {angle.title}"
            try:
                hits = await self.searcher.search(
                    retry_query,
                    max_results=self.settings.results_per_angle,
                    preference=angle.source_preference,
                )
            except Exception:  # noqa: BLE001
                hits = []
            if hits:
                warnings.append(f"'{angle.title}': primary query returned nothing; used fallback query")

        sources: list[Source] = []
        for hit in hits:
            source = await self._register(hit)
            if source is not None:
                sources.append(source)

        if not sources:
            warnings.append(f"'{angle.title}': no sources found; section left empty")
            return _DiveResult(
                section=Section(
                    index=0,
                    title=angle.title,
                    query=angle.query,
                    summary="",
                    open_questions=["No sources were found for this angle."],
                ),
                warnings=warnings,
                searches=getattr(self.searcher, "calls", 0) - searches_before,
            )

        await self._fetch_sources(
            [s for s in sources if not s.fetched][: max(0, self.settings.fetch_top_n)],
            angle.title,
        )

        def analysis_sources():
            # Freeze each angle's actual prompt window before another fetch can change it.
            ranked = self._sorted_sources(sources)[: self.settings.results_per_angle]
            return [src.model_copy(update={
                "content": redact(src.content[:self.settings.max_content_chars])[:self.settings.max_content_chars],
                "snippet": redact(src.snippet[:600])[:600],
            }) for src in ranked]

        ordered = analysis_sources()

        draft, analysis_error = await self._analyse(intent, angle, ordered)
        if analysis_error:
            warnings.append(analysis_error)

        allowed_ids = {source.id for source in ordered}
        source_map = {source.id: source for source in ordered}
        evidence, citation_warnings = validate_evidence(
            draft.evidence, allowed_ids, source_map, label=angle.title
        )

        # Rescue pass: a section with no citable evidence often means the first
        # batch of pages were navigational shells (e.g. a filing index). Read the
        # next batch and retry once before giving up on the angle.
        if not evidence:
            extra = [s for s in sources if not s.fetched][: max(0, self.settings.fetch_top_n)]
            if extra:
                self._emit(f"Rescue fetch: {len(extra)} more pages for '{angle.title}'...")
                await self._fetch_sources(extra, angle.title)
                ordered = analysis_sources()
                allowed_ids = {source.id for source in ordered}
                source_map = {source.id: source for source in ordered}
                draft, analysis_error = await self._analyse(intent, angle, ordered)
                if analysis_error:
                    warnings.append(analysis_error)
                evidence, citation_warnings = validate_evidence(
                    draft.evidence, allowed_ids, source_map, label=angle.title
                )

        self._dropped_claims += sum(
            1 for warning in citation_warnings if "dropped uncited claim" in warning
        )
        warnings.extend(citation_warnings)
        if not evidence:
            warnings.append(f"'{angle.title}': no claims survived citation checks")

        section = Section(
            index=0,
            title=angle.title,
            query=angle.query,
            summary=draft.summary.strip(),
            evidence=evidence,
            open_questions=[q for q in draft.open_questions if q.strip()],
            source_ids=[source.id for source in ordered],
        )
        return _DiveResult(
            section=section,
            warnings=warnings,
            searches=getattr(self.searcher, "calls", 0) - searches_before,
        )

    async def _fetch_sources(self, sources: list[Source], label: str) -> None:
        if not sources:
            return
        self._emit(f"Fetching {len(sources)} pages for '{label}'...")
        results = await asyncio.gather(
            *(self.fetcher.fetch(source.url) for source in sources),
            return_exceptions=True,
        )
        for source, result in zip(sources, results, strict=False):
            if isinstance(result, Exception):
                source.fetch_status = type(result).__name__
                continue
            if result.text:
                source.fetched = True
                source.fetch_status = f"HTTP {result.status}"
                source.content = result.text
                source.content_chars = len(result.text)
                source.excerpt = result.text[:400]
                source.published_at = getattr(result, "published_at", None)
                if result.title and len(result.title) > len(source.title):
                    source.title = result.title
            else:
                source.fetch_status = result.error or "empty body"

    async def _analyse(
        self, intent: Intent, angle: ResearchAngle, ordered: list[Source]
    ) -> tuple[SectionDraft, str | None]:
        try:
            draft = await self.llm.analyse_section(
                intent, angle, ordered, max_chars=self.settings.max_content_chars
            )
            return draft, None
        except Exception as exc:  # noqa: BLE001
            return (
                SectionDraft(
                    summary="",
                    open_questions=["The analysis step failed for this angle."],
                ),
                f"'{angle.title}': analysis failed ({type(exc).__name__})",
            )

    async def _synthesise(
        self, intent: Intent, sections: list[Section], sources: list[Source]
    ) -> SynthesisDraft:
        try:
            return await self.llm.synthesise(intent, sections, sources)
        except Exception as exc:  # noqa: BLE001
            self._warn(f"Synthesis model failed ({type(exc).__name__}); used extractive summary.")
            return self._fallback_synthesis(sections)

    def _fallback_synthesis(self, sections: list[Section]) -> SynthesisDraft:
        summaries = [s.summary.strip() for s in sections if s.summary.strip()]
        claims: list[KeyPoint] = []
        risks: list[Risk] = []
        watch: list[str] = []
        for section in sections:
            for item in section.evidence[:2]:
                claims.append(KeyPoint(point=item.claim, source_ids=item.source_ids))
            for question in section.open_questions[:1]:
                risks.append(Risk(risk=question))
                watch.append(question)
        executive = " ".join(summaries)[:1200] or "No summary could be produced from the collected sources."
        return SynthesisDraft(
            executive_summary=executive,
            key_takeaways=claims[:6],
            risks=risks[:5],
            conflicts=[],
            watch_next=watch[:6],
        )

    # ------------------------------------------------------------ bookkeeping
    def _finalise_sources(self, sections: list[Section]) -> list[Source]:
        """Renumber sources in section order and remap every citation."""
        mapping: dict[str, str] = {}
        final: list[Source] = []
        for section in sections:
            new_ids: list[str] = []
            for old_id in section.source_ids:
                if old_id not in mapping:
                    source = self._sources.get(old_id)
                    if source is None:
                        continue
                    new_id = f"S{len(final) + 1}"
                    mapping[old_id] = new_id
                    final.append(source.model_copy(update={"id": new_id}))
                if mapping[old_id] not in new_ids:
                    new_ids.append(mapping[old_id])
            section.source_ids = new_ids
            for item in section.evidence:
                item.source_ids = [mapping[i] for i in item.source_ids if i in mapping]
            section.evidence = [e for e in section.evidence if e.source_ids]
        return final

    def _count_dropped(self) -> int:
        return self._dropped_claims

    def _unique_warnings(self) -> list[str]:
        warnings: list[str] = []
        seen: set[str] = set()
        for warning in self._warnings:
            key = warning.strip()
            if not key or key in seen:
                continue
            seen.add(key)
            warnings.append(key)

        errors = getattr(self.searcher, "errors", [])
        for error in errors[-3:]:
            message = f"Search warning: {error}"
            if message not in seen:
                seen.add(message)
                warnings.append(message)
        return warnings[:40]
