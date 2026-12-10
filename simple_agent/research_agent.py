"""Public async entry point for the deep research agent.

The Gradio UI, the FastAPI streaming endpoint and the CLI all go through
``deep_research()`` so there is exactly one orchestration path.

``deep_research()`` is an async generator: it yields :class:`ResearchProgress`
events while the pipeline works, then one :class:`ResearchReport` when the run
is complete.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel

from research import ResearchPipeline, Settings
from research.fetch import FetchResult, PageFetcher
from research.llm import ResearchLLM
from research.models import (
    Intent,
    ResearchAngle,
    ResearchPlan,
    ResearchReport,
    Section,
    SectionDraft,
    Source,
    SynthesisDraft,
)
from research.search import DuckDuckGoSearch, SearchHit

#: Public name used by the API/UI for one validated report section.
ResearchSection = Section

Depth = Literal["quick", "deep"]
ModelPreference = Literal["primary", "fallback"]

#: Quick scans keep the same workflow but spend a smaller budget.
_QUICK_OVERRIDES: dict[str, int] = {
    "num_angles": 3,
    "discovery_results": 6,
    "results_per_angle": 4,
    "fetch_top_n": 2,
    "max_content_chars": 4000,
}


class ResearchProgress(BaseModel):
    """One stage update emitted while a run is in flight."""

    type: Literal["progress"] = "progress"
    message: str
    state: str = "searching"


def settings_for(depth: str) -> Settings:
    """Map the UI depth control onto a research budget."""
    settings = Settings.from_env()
    if depth == "quick":
        return replace(settings, **_QUICK_OVERRIDES)
    return settings


def state_for_message(message: str) -> str:
    """Mirror the UI state machine so server and client agree.

    Order matters: "Planning research angles" also contains the word
    "research", so the planning checks must run before the search checks.
    """
    normalized = message.lower()
    if "intent" in normalized:
        return "classifying"
    if "plan" in normalized or "angle" in normalized:
        return "planning"
    if "fetch" in normalized or "read" in normalized:
        return "crawling"
    if "synth" in normalized:
        return "synthesizing"
    if normalized.startswith("done:"):
        return "complete"
    if "discovery" in normalized or "search" in normalized:
        return "searching"
    return "searching"


class SearchTool(DuckDuckGoSearch):
    """DuckDuckGo client configured from the project settings.

    Subclasses (and tests) can override ``_raw_search`` to supply results
    without touching the network; ``search_snippets`` normalises them into
    :class:`SearchHit` objects.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        resolved = settings or Settings.from_env()
        super().__init__(
            max_results=resolved.results_per_angle,
            min_interval=resolved.search_min_interval,
            timeout=resolved.search_timeout,
        )


class FetchTool:
    """Thin adapter around the project's page/PDF fetcher."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.fetcher = PageFetcher(
            timeout=settings.page_timeout,
            max_chars=settings.max_content_chars,
            max_concurrency=settings.fetch_concurrency,
        )

    async def fetch(self, url: str) -> FetchResult:
        return await self.fetcher.fetch(url)

    async def close(self) -> None:
        await self.fetcher.close()


class ResearchAgents:
    """Named view of the four typed model jobs used by the pipeline."""

    def __init__(self, llm: ResearchLLM) -> None:
        self.llm = llm

    async def classify(self, query: str) -> Intent:
        return await self.llm.detect_intent(query)

    async def plan(
        self, intent: Intent, discovery: list[SearchHit], *, num_angles: int = 4
    ) -> ResearchPlan:
        return await self.llm.plan(intent, discovery, num_angles=num_angles)

    async def analyse(
        self, intent: Intent, angle: ResearchAngle, sources: list[Source]
    ) -> SectionDraft:
        return await self.llm.analyse_section(intent, angle, sources)

    async def synthesise(
        self, intent: Intent, sections: list[Section], sources: list[Source]
    ) -> SynthesisDraft:
        return await self.llm.synthesise(intent, sections, sources)


def _create_pipeline(
    settings: Settings,
    progress: Callable[[str], None] | None,
) -> ResearchPipeline:
    """Build the pipeline for one run (the seam used by tests)."""
    fetch_tool = FetchTool(settings)
    return ResearchPipeline(
        settings=settings,
        llm=ResearchLLM(settings, model_preference=settings.model_preference),
        searcher=SearchTool(settings),
        fetcher=fetch_tool.fetcher,
        progress=progress,
    )


async def deep_research(
    query: str,
    *,
    depth: str = "deep",
    model_preference: str = "primary",
    progress: Callable[[str], None] | None = None,
) -> AsyncIterator[ResearchProgress | ResearchReport]:
    """Run one research request, streaming progress then the final report."""
    query = (query or "").strip()
    if not query:
        raise ValueError("Query must not be empty")
    if depth not in ("quick", "deep"):
        depth = "deep"
    if model_preference not in ("primary", "fallback"):
        model_preference = "primary"

    settings = replace(settings_for(depth), model_preference=model_preference)
    queue: asyncio.Queue[str] = asyncio.Queue()
    pipeline = _create_pipeline(settings, queue.put_nowait)
    task = asyncio.create_task(pipeline.run(query))
    try:
        while not task.done():
            getter = asyncio.create_task(queue.get())
            try:
                done, _ = await asyncio.wait(
                    {task, getter}, return_when=asyncio.FIRST_COMPLETED
                )
            finally:
                if not getter.done():
                    getter.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await getter
            if getter in done:
                message = getter.result()
                if progress is not None:
                    progress(message)
                yield ResearchProgress(message=message, state=state_for_message(message))

        while not queue.empty():
            message = queue.get_nowait()
            if progress is not None:
                progress(message)
            yield ResearchProgress(message=message, state=state_for_message(message))

        report = await task
        yield report
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await pipeline.fetcher.close()


async def run_research(
    query: str,
    *,
    depth: str = "deep",
    model_preference: str = "primary",
    progress: Callable[[str], None] | None = None,
) -> ResearchReport:
    """Non-streaming convenience wrapper used by the CLI and tests."""
    async for item in deep_research(
        query,
        depth=depth,
        model_preference=model_preference,
        progress=progress,
    ):
        if isinstance(item, ResearchReport):
            return item
    raise RuntimeError("The research run finished without producing a report")
