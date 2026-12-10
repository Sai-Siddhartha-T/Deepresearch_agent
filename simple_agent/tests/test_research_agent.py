from __future__ import annotations

import asyncio

from research.fetch import _html_to_text, _page_metadata
from research.models import Intent, IntentKind, ResearchReport
from research_agent import SearchTool, deep_research


def test_beautifulsoup_extraction_removes_page_chrome() -> None:
    html = """
    <html>
      <head><title>Quarterly report</title><script>do not include me</script></head>
      <body>
        <nav>Navigation item</nav>
        <main><h1>Quarterly results</h1><p>Revenue increased during the quarter.</p></main>
        <footer>Footer links</footer>
      </body>
    </html>
    """

    text = _html_to_text(html, "https://example.com/report")

    assert "Quarterly results" in text
    assert "Revenue increased" in text
    assert "Navigation item" not in text
    assert "Footer links" not in text
    assert "do not include me" not in text
    assert _page_metadata(html) == ("Quarterly report", None)


def test_search_tool_returns_normalized_snippets() -> None:
    class FakeSearchTool(SearchTool):
        async def _raw_search(self, query: str, limit: int) -> list[dict]:
            assert query == "battery research"
            return [
                {
                    "title": "Research summary",
                    "href": "https://example.com/report",
                    "body": "A useful search snippet.",
                }
            ]

    results = asyncio.run(FakeSearchTool().search_snippets("battery research"))

    assert len(results) == 1
    assert results[0].title == "Research summary"
    assert results[0].url == "https://example.com/report"
    assert results[0].snippet == "A useful search snippet."


def test_deep_research_streams_progress_then_report(monkeypatch) -> None:
    report = ResearchReport(
        query="climate policy",
        intent=Intent(kind=IntentKind.QUERY, normalized_query="climate policy"),
    )

    class FakeFetcher:
        closed = False

        async def close(self) -> None:
            self.closed = True

    class FakePipeline:
        def __init__(self, progress) -> None:
            self.progress = progress
            self.fetcher = FakeFetcher()

        async def run(self, query: str) -> ResearchReport:
            assert query == "climate policy"
            self.progress("Finding research angles...")
            self.progress("Reading sources...")
            return report

    pipeline = None

    def create_pipeline(settings, progress):
        nonlocal pipeline
        pipeline = FakePipeline(progress)
        return pipeline

    monkeypatch.setattr("research_agent._create_pipeline", create_pipeline)

    async def collect():
        return [update async for update in deep_research("  climate policy  ")]

    updates = asyncio.run(collect())

    assert [update.message for update in updates[:-1]] == [
        "Finding research angles...",
        "Reading sources...",
    ]
    assert updates[-1] is report
    assert pipeline is not None
    assert pipeline.fetcher.closed
