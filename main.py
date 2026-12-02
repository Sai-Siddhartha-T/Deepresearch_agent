"""Deep Research Agent - DuckDuckGo research with cited, structured reports.

Run ``python main.py`` for the Gradio UI, ``python cli.py "NVDA"`` for the CLI,
or ``uvicorn api:app`` for the streaming API used by the spatial Next.js UI.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import gradio as gr
from markdown_it import MarkdownIt
from dotenv import load_dotenv

from research.privacy import protect_service_logs, redact
from research.render import render_markdown
from research_agent import ResearchProgress, deep_research

load_dotenv()

REPORTS_DIR = Path(__file__).parent / "reports"
_DISPLAY = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")

EXAMPLES = [
    "NVDA",
    "MSFT stock",
    "How is the EU AI Act affecting foundation-model providers?",
    "What is the current state of solid-state battery commercialisation?",
]


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return (slug or "report")[:60]


def _write_report(markdown: str, query: str) -> str:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{_slugify(query)}-{time.strftime('%Y%m%d-%H%M%S')}.md"
    path.write_text(markdown, encoding="utf-8")
    return str(path)


async def interact(query: str):
    """Consume ``deep_research()`` and stream status, Markdown and a download."""
    query = redact((query or "").strip())
    if not query:
        yield "Enter a question or ticker to start.", "", None
        return

    started = time.perf_counter()
    log: list[str] = ["Starting research run..."]
    report = None

    def status_block() -> str:
        elapsed = time.perf_counter() - started
        lines = [f"**Working... {elapsed:.0f}s**", ""] + [f"- {line}" for line in log[-12:]]
        return "\n".join(lines)

    try:
        async for item in deep_research(query, depth="deep", model_preference="primary"):
            if isinstance(item, ResearchProgress):
                log.append(item.message)
                yield _DISPLAY.render(status_block()), "", None
            else:
                report = item

        if report is None:
            raise RuntimeError("The research run finished without a report")

        markdown = render_markdown(report)
        path = _write_report(markdown, query)
        elapsed = time.perf_counter() - started
        summary = (
            f"**Report ready in {elapsed:.0f}s** - {len(report.sections)} angles, "
            f"{report.stats.sources} sources ({report.stats.sources_fetched} fetched), "
            f"{report.stats.claims} cited claims ({report.stats.claims_verified} quote-verified).\n\n"
            f"Subject: **{report.intent.subject}**"
        )
        yield _DISPLAY.render(summary), _DISPLAY.render(markdown), path
    except Exception as exc:  # noqa: BLE001 - surface the failure in the UI
        yield f"**Research run failed:** {type(exc).__name__}", "", None


# Backwards-compatible alias for the previous Gradio handler name.
research = interact


with gr.Blocks(title="Deep Research Agent") as demo:
    gr.Markdown(
        "# Deep Research Agent\n"
        "Enter a **stock ticker** (e.g. `NVDA`) or a **free-text question**. "
        "The agent runs a DuckDuckGo discovery search, plans 3-4 research angles, "
        "searches and reads the web for each angle in parallel, then writes a cited report."
    )
    with gr.Row():
        query_box = gr.Textbox(
            label="Query or ticker",
            placeholder="NVDA, MSFT stock, or a research question...",
            lines=2,
            scale=5,
        )
        run_button = gr.Button("Run research", variant="primary", scale=1)
    gr.Examples(examples=EXAMPLES, inputs=query_box)
    status_box = gr.HTML("Ready.")
    report_box = gr.HTML(label="Report")
    download = gr.File(label="Download Markdown report")

    run_button.click(interact, inputs=query_box, outputs=[status_box, report_box, download])
    query_box.submit(interact, inputs=query_box, outputs=[status_box, report_box, download])


def main() -> None:
    protect_service_logs()
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7860,
        share=False,
        inbrowser=True,
        show_error=False,
    )


if __name__ == "__main__":
    main()
