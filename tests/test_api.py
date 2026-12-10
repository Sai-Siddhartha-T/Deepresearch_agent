"""Tests for the streaming API and the public research_agent entry point."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

import api
import research_agent
from research.models import Intent, IntentKind, ResearchReport, ResearchStats
from research_agent import (
    ResearchProgress,
    deep_research,
    settings_for,
    state_for_message,
)


def _report() -> ResearchReport:
    return ResearchReport(
        query="NVDA",
        intent=Intent(
            kind=IntentKind.TICKER,
            normalized_query="Research NVIDIA",
            ticker="NVDA",
            company="NVIDIA",
        ),
        executive_summary="NVIDIA leads AI accelerators.",
        stats=ResearchStats(sources=0, claims=0),
    )


def test_state_and_depth_mapping() -> None:
    assert state_for_message("Detecting intent and resolving the entity...") == "classifying"
    assert state_for_message("Discovery search: NVDA") == "searching"
    assert state_for_message("Planning research angles...") == "planning"
    assert state_for_message("Fetching 3 pages for 'SWOT'...") == "crawling"
    assert state_for_message("Synthesising the report...") == "synthesizing"
    assert state_for_message("Done: 4 sources") == "complete"

    assert settings_for("quick").num_angles == 3
    assert settings_for("quick").fetch_top_n == 2
    assert settings_for("deep").num_angles == 4


def test_deep_research_streams_progress_then_report(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeFetcher:
        closed = False

        async def close(self) -> None:
            FakeFetcher.closed = True

    class FakePipeline:
        def __init__(self, progress):
            self.progress = progress
            self.fetcher = FakeFetcher()

        async def run(self, query: str) -> ResearchReport:
            self.progress("Detecting intent and resolving the entity...")
            await asyncio.sleep(0)
            self.progress("Synthesising the report...")
            return _report()

    def fake_create_pipeline(settings, progress):
        return FakePipeline(progress)

    monkeypatch.setattr(research_agent, "_create_pipeline", fake_create_pipeline)

    async def collect():
        return [item async for item in deep_research("NVDA", depth="quick")]

    items = asyncio.run(collect())
    assert [item.type for item in items if isinstance(item, ResearchProgress)] == [
        "progress",
        "progress",
    ]
    assert isinstance(items[-1], ResearchReport)
    assert items[-1].intent.ticker == "NVDA"
    assert FakeFetcher.closed is True


def test_api_streams_sse_progress_and_report(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_deep_research(query, *, depth="deep", model_preference="primary", progress=None):
        yield ResearchProgress(message="Detecting intent...", state="classifying")
        yield _report()

    monkeypatch.setattr(api, "deep_research", fake_deep_research)
    client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 12345))

    with client.stream(
        "POST",
        "/api/research",
        json={"query": "NVDA", "depth": "quick", "model_preference": "fallback"},
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())

    events = [
        json.loads(line[5:].strip())
        for line in body.splitlines()
        if line.startswith("data:")
    ]
    assert [event["type"] for event in events] == ["progress", "report"]
    assert events[0]["state"] == "classifying"
    assert "# Deep Research Report" in events[1]["markdown"]
    assert events[1]["report"]["sources"] == []
    assert events[1]["report"]["stats"]["sources"] == 0


@pytest.mark.parametrize("query", ["", " \t\n "])
def test_api_rejects_empty_query(query: str) -> None:
    client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 12345))
    response = client.post("/api/research", json={"query": query})
    assert response.status_code == 422


def test_health_endpoint() -> None:
    client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 12345))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
def test_local_browser_can_preflight_workspace_edits(method: str) -> None:
    client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 12345))
    response = client.options("/api/workspace/projects/example", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": method,
    })
    assert response.is_success
    assert method in response.headers["access-control-allow-methods"]


def test_privacy_before_stream_history_and_errors(monkeypatch):
    private = "fixture@example.org"
    secret = "sk-synthetic0123456789012345"
    seen = []
    async def fake(query, **kwargs):
        seen.append(query)
        yield ResearchProgress(message=secret)
        yield _report().model_copy(update={"query": private, "executive_summary": secret})
    monkeypatch.setattr(api, "deep_research", fake)
    client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 12345))
    response = client.post("/api/research", json={"query": private + " " + secret})
    assert response.is_success and "REDACTED_EMAIL" in response.text
    assert private not in response.text and secret not in response.text
    assert seen == ["[REDACTED_EMAIL] [REDACTED_SECRET]"]
    history = client.post("/api/workspace/history/sanitize", json={"reports": [
        {"id": "old", "query": private, "title": private, "markdown": secret, "sources": []}
    ]})
    assert history.is_success and private not in history.text and secret not in history.text
    invalid = client.post("/api/research", json={"depth": private, "query": secret})
    assert invalid.status_code == 422 and private not in invalid.text and secret not in invalid.text
    assert client.post("/api/research", content=b"x"*70000).status_code == 413
    assert client.get("/health", headers={"host":"unrelated.example"}).status_code == 403
    remote = TestClient(api.app, base_url="http://localhost", client=("192.0.2.1", 12345))
    assert remote.get("/api/workspace/projects").status_code == 403
    monkeypatch.setenv("FIELDNOTE_PRIVATE_TERMS", "invalid")
    assert client.post("/api/research", json={"query": private}).status_code == 503
    assert len(seen) == 1
