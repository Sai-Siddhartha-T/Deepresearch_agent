"""Hermetic end-to-end tests: fake search, fake fetch, fake LLM."""

from __future__ import annotations

import asyncio

from research.fetch import FetchResult
from research.heuristics import guess_intent, looks_like_ticker
from research.models import (
    Evidence,
    Intent,
    IntentKind,
    KeyPoint,
    ResearchAngle,
    ResearchPlan,
    Risk,
    SectionDraft,
    SourceTier,
    SynthesisDraft,
)
from research.pipeline import ResearchPipeline
from research.render import render_markdown
from research.search import (
    SearchHit,
    canonical_url,
    normalise_url,
    rank_hits,
    source_tier,
)


class FakeSearcher:
    def __init__(self, hits_by_query: dict[str, list[SearchHit]]) -> None:
        self.hits_by_query = hits_by_query
        self.calls = 0
        self.errors: list[str] = []
        self.queries: list[str] = []

    async def search(self, query, *, max_results=None, preference="analysis"):
        self.calls += 1
        self.queries.append(query)
        hits = list(self.hits_by_query.get(query, []))
        return rank_hits(hits, preference=preference)


class FakeFetcher:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.calls = 0
        self.closed = False

    async def fetch(self, url: str) -> FetchResult:
        self.calls += 1
        text = self.pages.get(url)
        if text is None:
            return FetchResult(url=url, status=404, error="HTTP 404")
        return FetchResult(url=url, status=200, text=text, title="")

    async def close(self) -> None:
        self.closed = True


class FakeLLM:
    def __init__(self) -> None:
        self.section_calls = 0
        self.synthesis_inputs: list[list] = []

    async def detect_intent(self, query: str) -> Intent:
        return Intent(
            kind=IntentKind.TICKER,
            normalized_query="Research NVIDIA (NVDA)",
            ticker="NVDA",
            company="NVIDIA",
            sector="Semiconductors",
            context=["GPUs", "AI accelerators", "data center"],
            search_query="NVIDIA NVDA company overview",
        )

    async def plan(self, intent, discovery, *, num_angles=4) -> ResearchPlan:
        return ResearchPlan(
            angles=[
                ResearchAngle(
                    title="Business model and SWOT",
                    query="NVIDIA SWOT analysis",
                    focus="segments, moat",
                ),
                ResearchAngle(
                    title="Stock performance",
                    query="NVDA stock performance 12 months",
                    source_preference="news",
                ),
                ResearchAngle(
                    title="Competition",
                    query="NVIDIA competitors market share",
                ),
                ResearchAngle(
                    title="Latest results and guidance",
                    query="NVIDIA quarterly results guidance site:sec.gov",
                    source_preference="primary",
                ),
            ]
        )

    async def analyse_section(self, intent, angle, sources, *, max_chars=6000):
        self.section_calls += 1
        primary = sources[0]
        quote = primary.content[:60] if primary.content else (primary.snippet[:60] or None)
        return SectionDraft(
            summary=f"{angle.title}: summary built from {len(sources)} sources.",
            evidence=[
                Evidence(
                    claim=f"{angle.title} supported claim with a number like 60.9 billion.",
                    source_ids=[primary.id],
                    quote=quote,
                    confidence="high",
                ),
                Evidence(
                    claim="Hallucinated claim citing a source that does not exist.",
                    source_ids=["S999"],
                ),
                Evidence(
                    claim="Claim citing a source used by a different angle.",
                    source_ids=["S1"] if primary.id != "S1" else ["S2"],
                ),
            ],
            open_questions=["What is the 2027 outlook?"],
        )

    async def synthesise(self, intent, sections, sources) -> SynthesisDraft:
        self.synthesis_inputs.append(list(sections))
        first_ids = [s.id for s in sources[:2]]
        return SynthesisDraft(
            executive_summary="NVIDIA leads AI accelerators; results and guidance are the key swing factors.",
            key_takeaways=[
                KeyPoint(point="Data center demand drives growth.", source_ids=first_ids),
                KeyPoint(point="Takeaway citing a bogus id.", source_ids=["S999"]),
            ],
            risks=[Risk(risk="Export controls could cap revenue.", source_ids=first_ids[:1])],
            conflicts=[],
            watch_next=["Next 10-Q revenue", "Gross margin guide"],
        )


def _hits() -> dict[str, list[SearchHit]]:
    return {
        "NVIDIA NVDA company overview": [
            SearchHit("NVIDIA investor relations", "https://investor.nvidia.com/results", "Earnings releases", 0),
            SearchHit("NVIDIA news", "https://www.reuters.com/technology/nvidia", "News coverage", 1),
        ],
        "NVIDIA SWOT analysis": [
            SearchHit("NVIDIA SWOT", "https://www.sec.gov/Archives/nvda-10k", "10-K strengths", 0),
            SearchHit("NVIDIA SWOT duplicate", "https://www.sec.gov/Archives/nvda-10k?utm_source=x", "dup", 1),
        ],
        "NVDA stock performance 12 months": [
            SearchHit("NVDA performance", "https://www.reuters.com/markets/nvda", "Stock up", 0),
            SearchHit("NVIDIA investor relations", "https://investor.nvidia.com/results", "dup", 1),
        ],
        "NVIDIA competitors market share": [
            SearchHit("NVIDIA vs AMD", "https://www.bloomberg.com/nvidia-amd", "Market share", 0),
        ],
        "NVIDIA quarterly results guidance site:sec.gov": [
            SearchHit("NVIDIA 10-Q", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany", "10-Q", 0),
        ],
    }


def _pipeline() -> tuple[ResearchPipeline, FakeSearcher, FakeFetcher, FakeLLM]:
    searcher = FakeSearcher(_hits())
    fetcher = FakeFetcher(
        {
            "https://investor.nvidia.com/results": (
                "NVIDIA reported revenue of 60.9 billion dollars for fiscal 2025, "
                "up 114 percent year over year, driven by data center demand."
            ),
            "https://www.sec.gov/Archives/nvda-10k": (
                "Our GPU platforms serve data center, gaming and automotive markets. "
                "Competition is intense and export controls create risk."
            ),
            "https://www.reuters.com/markets/nvda": (
                "NVIDIA shares rose over the last twelve months as AI spending accelerated."
            ),
        }
    )
    llm = FakeLLM()
    pipeline = ResearchPipeline(llm=llm, searcher=searcher, fetcher=fetcher)
    return pipeline, searcher, fetcher, llm


def test_ticker_heuristics() -> None:
    assert looks_like_ticker("NVDA") == "NVDA"
    assert looks_like_ticker("$BRK.B") == "BRK.B"
    assert looks_like_ticker("NVDA stock") == "NVDA"
    assert looks_like_ticker("What is the state of AI in healthcare?") is None
    assert looks_like_ticker("stock market outlook") is None
    assert guess_intent("NVDA").kind is IntentKind.TICKER
    assert guess_intent("quantum computing timeline").kind is IntentKind.QUERY


def test_search_urls_and_ranking() -> None:
    assert canonical_url("https://example.com/a?utm_source=x&id=2") == "https://example.com/a?id=2"
    assert normalise_url("https://www.example.com/a/") == "example.com/a"
    assert normalise_url("//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpage") == "example.com/page"
    assert normalise_url("https://duckduckgo.com/y.js?ad=1") == ""
    assert source_tier("https://www.sec.gov/x") is SourceTier.PRIMARY
    assert source_tier("https://www.reuters.com/x") is SourceTier.REPUTABLE
    ranked = rank_hits(
        [
            SearchHit("Social", "https://www.reddit.com/r/x", "", 0),
            SearchHit("Filing", "https://www.sec.gov/filing", "", 1),
        ],
        preference="primary",
    )
    assert ranked[0].url.startswith("https://www.sec.gov")


def test_pipeline_end_to_end_with_citation_validation() -> None:
    pipeline, searcher, _fetcher, llm = _pipeline()
    report = asyncio.run(pipeline.run("NVDA"))

    # One discovery search + one search per angle.
    assert searcher.calls == 5
    assert len(searcher.queries) == 5
    assert llm.section_calls == 4

    # Every angle became a numbered section with evidence.
    assert [s.index for s in report.sections] == [1, 2, 3, 4]
    assert all(section.evidence for section in report.sections)

    # Source ids are contiguous and unique after renumbering.
    ids = [source.id for source in report.sources]
    assert ids == [f"S{i}" for i in range(1, len(ids) + 1)]
    assert len(set(ids)) == len(ids)
    assert len(ids) == 6  # duplicate URLs collapsed

    source_map = report.source_map()
    for section in report.sections:
        for item in section.evidence:
            assert item.source_ids, "evidence must always carry a citation"
            for source_id in item.source_ids:
                assert source_id in source_map

    # The fabricated S999 citations never survive.
    assert all("S999" not in item.source_ids for s in report.sections for item in s.evidence)
    assert all("S999" not in kp.source_ids for kp in report.key_takeaways)
    assert any("dropped uncited claim" in w for w in report.warnings)

    # At least one quote was verified against fetched text.
    assert report.stats.claims_verified >= 1
    assert report.stats.claims == sum(len(s.evidence) for s in report.sections)
    assert report.stats.sources == len(report.sources)
    assert report.stats.sources_fetched >= 2

    markdown = render_markdown(report)
    assert "# Deep Research Report: NVIDIA (NVDA)" in markdown
    assert "## Executive summary" in markdown
    assert "## 1. Business model and SWOT" in markdown
    assert "## Risks and uncertainties" in markdown
    assert "## Conflicting information" in markdown
    assert "## What to watch next" in markdown
    assert "## Sources" in markdown
    assert "[S1:" in markdown
    assert "](<https://" in markdown
    assert "S999" not in markdown
    assert "DuckDuckGo" in markdown


def test_pipeline_falls_back_when_planner_fails() -> None:
    class BrokenPlanner(FakeLLM):
        async def plan(self, intent, discovery, *, num_angles=4):
            raise RuntimeError("model unavailable")

    searcher = FakeSearcher(_hits())
    fetcher = FakeFetcher({})
    pipeline = ResearchPipeline(llm=BrokenPlanner(), searcher=searcher, fetcher=fetcher)
    report = asyncio.run(pipeline.run("NVDA"))

    assert len(report.sections) == 4
    assert any("Planner model failed" in w for w in report.warnings)
    assert any("SEC filings" in angle.title for angle in report.angles)


def test_quote_verification_requires_contiguous_text() -> None:
    from research.citations import validate_evidence
    from research.models import Source

    source = Source(
        id="S1",
        title="Earnings release",
        url="https://example.com/earnings",
        content=(
            "NVIDIA reported revenue of 115.8 billion dollars for the third quarter. "
            "GAAP gross margins were 74.8 percent for the same period."
        ),
    )
    stitched = (
        "NVIDIA reported revenue of 115.8 billion dollars for the third quarter ... "
        "GAAP gross margins were 74.8 percent for the same period."
    )
    kept, warnings = validate_evidence(
        [Evidence(claim="Revenue and margins both grew.", source_ids=["S1"], quote=stitched)],
        {"S1"},
        {"S1": source},
    )
    assert len(kept) == 1
    assert kept[0].verified is False
    assert warnings

    kept, warnings = validate_evidence(
        [Evidence(claim="Invented figure.", source_ids=["S1"], quote="Revenue was 999 billion in 1999.")],
        {"S1"},
        {"S1": source},
    )
    assert kept[0].verified is False
    assert kept[0].confidence == "low"
    assert any("unverified quote" in w for w in warnings)


def test_navigation_pages_rank_below_direct_filings() -> None:
    ranked = rank_hits(
        [
            SearchHit(
                "EDGAR browse",
                "https://www.sec.gov/edgar/browse/?CIK=0001045810",
                "",
                0,
            ),
            SearchHit(
                "10-Q document",
                "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000123/nvda-20261025.htm",
                "",
                1,
            ),
        ],
        preference="primary",
    )
    assert "Archives" in ranked[0].url


def test_synthesis_failure_produces_extractive_report() -> None:
    class BrokenSynthesis(FakeLLM):
        async def synthesise(self, intent, sections, sources):
            raise RuntimeError("quota exceeded")

    pipeline = ResearchPipeline(
        llm=BrokenSynthesis(), searcher=FakeSearcher(_hits()), fetcher=FakeFetcher({})
    )
    report = asyncio.run(pipeline.run("NVDA"))

    assert report.executive_summary
    assert report.key_takeaways
    assert any("Synthesis model failed" in w for w in report.warnings)
    assert "## Executive summary" in render_markdown(report)

def test_web_quote_outside_supplied_window_is_weak():
    from research.config import Settings

    url = "https://example.org/results"
    hidden = "Excluded from model context."
    class HallucinatingLLM(FakeLLM):
        async def analyse_section(self, intent, angle, sources, *, max_chars):
            assert hidden not in sources[0].prompt_block(max_chars)
            return SectionDraft(summary="", evidence=[
                Evidence(claim="A result", quote=hidden, source_ids=[sources[0].id], verified=True)
            ])

    pipeline = ResearchPipeline(
        searcher=FakeSearcher({"cobalt": [SearchHit("Release", url)]}),
        fetcher=FakeFetcher({url: "Visible " * 20 + hidden}),
        llm=HallucinatingLLM(), settings=Settings(max_content_chars=32),
    )
    result = asyncio.run(pipeline._dive(guess_intent("cobalt"), ResearchAngle(title="Output", query="cobalt")))
    assert len(result.section.evidence) == 1
    assert not result.section.evidence[0].verified
