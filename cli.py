"""CLI for the deep research agent.

Usage:
    python cli.py "NVDA"
    python cli.py "How is the EU AI Act affecting foundation-model providers?"
    python cli.py NVDA --out reports/nvda.md --json reports/nvda.json
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from dataclasses import replace
from pathlib import Path

from dotenv import load_dotenv

from research import ResearchPipeline, Settings
from research.privacy import protect_service_logs, redact, sanitize
from research.render import render_markdown


def _progress(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", file=sys.stderr, flush=True)


async def _run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    if args.angles:
        settings = replace(settings, num_angles=args.angles)
    pipeline = ResearchPipeline(settings=settings, progress=_progress)
    started = time.perf_counter()
    try:
        report = await pipeline.run(args.query)
    finally:
        close = getattr(pipeline.fetcher, "close", None)
        if close is not None:
            await close()

    markdown = render_markdown(report)
    elapsed = time.perf_counter() - started

    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown, encoding="utf-8")
        print(redact(f"Markdown report written to {path.resolve()}"), file=sys.stderr)
    elif not args.quiet:
        print(markdown)

    if args.json:
        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(sanitize(report).model_dump_json(indent=2), encoding="utf-8")
        print(redact(f"JSON report written to {path.resolve()}"), file=sys.stderr)

    print(
        f"Completed in {elapsed:.1f}s: {len(report.sections)} sections, "
        f"{report.stats.sources} sources ({report.stats.sources_fetched} fetched), "
        f"{report.stats.claims} cited claims.",
        file=sys.stderr,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    # Reports can contain non-ASCII text from PDFs; do not crash on cp1252 consoles.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass
    load_dotenv()
    protect_service_logs()
    parser = argparse.ArgumentParser(description="Run a DuckDuckGo-based deep research report.")
    parser.add_argument("query", help="Free-text research question or a stock ticker (e.g. NVDA)")
    parser.add_argument("--out", help="Write the Markdown report to this path")
    parser.add_argument("--json", help="Write the structured report JSON to this path")
    parser.add_argument("--angles", type=int, help="Number of research angles (3-4 recommended)")
    parser.add_argument("--quiet", action="store_true", help="Do not print the report to stdout")
    args = parser.parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
