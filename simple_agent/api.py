"""FastAPI streaming endpoint for the spatial research UI.

The browser talks to Next.js, which proxies ``POST /api/research`` here. The
response is Server-Sent Events:

    data: {"type": "progress", "message": "...", "state": "searching"}
    ...
    data: {"type": "report", "markdown": "...", "report": {"sources": [...]}}

Run with:  uvicorn api:app --reload --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import time
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from research.critic import review_report
from research.documents import DocumentError
from research.privacy import PrivacyUnavailable, protect_service_logs, redact, sanitize
from research.render import render_markdown
from research.workspace_api import router, startup
from research_agent import ResearchProgress, ResearchReport, deep_research

load_dotenv()

ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]


class ResearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=4000)
    depth: Literal["quick", "deep"] = "deep"
    model_preference: Literal["primary", "fallback"] = "primary"


@asynccontextmanager
async def lifespan(app):
    protect_service_logs()
    startup()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Deep Research API",
    description="Streams progress and cited research reports for the spatial UI.",
    version="1.0.0",
)
app.include_router(router)


class BodyLimit:
    """Count incoming bytes before the multipart parser can spool them to disk."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PATCH"}:
            return await self.app(scope, receive, send)
        path = scope["path"]
        limit = (8 * 1024 * 1024 + 64 * 1024 if path.endswith("/documents") else
                 16 * 1024 * 1024 if path.endswith(("/import", "/history/sanitize")) else 64 * 1024)
        length = dict(scope["headers"]).get(b"content-length")
        if length and (not length.isdigit() or len(length) > 12 or int(length) > limit):
            return await JSONResponse({"detail": "Request body exceeds the limit."}, status_code=413)(scope, receive, send)
        total = 0
        deadline = time.monotonic() + 60
        complete = False

        async def bounded_receive():
            nonlocal total, complete
            if complete:
                return await receive()
            try:
                async with asyncio.timeout(max(0, deadline - time.monotonic())):
                    message = await receive()
            except TimeoutError:
                raise HTTPException(408, "Upload deadline exceeded") from None
            total += len(message.get("body", b""))
            if total > limit:
                raise HTTPException(413, "Request body exceeds the limit")
            complete = not message.get("more_body", False)
            return message
        await self.app(scope, bounded_receive, send)


app.add_middleware(BodyLimit)


@app.exception_handler(PrivacyUnavailable)
async def unavailable(request, exc):
    return JSONResponse({"detail": "Local privacy detection is unavailable. Check the recognizer configuration."}, status_code=503)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse(
        {"detail": "Invalid request. Check the submitted fields and limits."}, status_code=422
    )


@app.exception_handler(DocumentError)
async def document_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)


@app.middleware("http")
async def local_browser(request, call_next):
    try:
        local = request.client and ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        local = False
    if not local or request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        return JSONResponse({"detail": "This workspace accepts loopback connections only."}, status_code=403)
    origin = request.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        return JSONResponse({"detail": "Unexpected browser origin"}, status_code=403)
    if request.url.path.startswith("/api/"):
        try:
            redact("")
        except PrivacyUnavailable as exc:
            return await unavailable(request, exc)
    result = await call_next(request)
    result.headers["Cache-Control"] = "no-store"
    return result


app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(sanitize(payload), ensure_ascii=False)}\n\n"


def _report_payload(report: ResearchReport) -> dict:
    """Only the metadata the UI needs; the Markdown carries the content."""
    return {
        "query": report.query,
        "intent": report.intent.model_dump(mode="json"),
        "stats": report.stats.model_dump(mode="json"),
        "warnings": report.warnings,
        "sources": [
            {
                "id": source.id,
                "title": source.title,
                "url": source.url,
                "domain": source.domain,
                "tier": source.tier.value,
                "fetched": source.fetched,
            }
            for source in report.sources
        ],
    }


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/api/research")
async def create_research(request: ResearchRequest) -> StreamingResponse:
    async def event_stream():
        try:
            async for item in deep_research(
                redact(request.query),
                depth=request.depth,
                model_preference=request.model_preference,
            ):
                if isinstance(item, ResearchProgress):
                    yield _sse(
                        {
                            "type": "progress",
                            "message": item.message,
                            "state": item.state,
                        }
                    )
                else:
                    markdown = render_markdown(item)
                    payload = _report_payload(item)
                    payload["analysis"] = await review_report(
                        markdown, [e.model_dump() for section in item.sections for e in section.evidence]
                        + [{"claim": t.point, "source_ids": t.source_ids} for t in item.key_takeaways],
                        [{**s.model_dump(), "content": s.content} for s in item.sources],
                        "web", request.model_preference,
                    )
                    yield _sse(
                        {
                            "type": "report",
                            "markdown": markdown,
                            "report": payload,
                        }
                    )
        except Exception as exc:  # noqa: BLE001 - stream the failure to the UI
            yield _sse(
                {
                    "type": "error",
                    "message": f"Research failed ({type(exc).__name__}).",
                }
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
