# Fieldnote Technology Stack

## Runtime

| Area | Technology |
| --- | --- |
| Python application | Python 3.12-compatible, FastAPI, Uvicorn |
| Agent workflows | Pydantic AI adapters, LangGraph, LangGraph SQLite checkpoints |
| Research orchestration | Async Python pipeline for discovery, planning, searching, fetching, analysis, citation validation, and synthesis |
| Document processing | pypdf, MarkdownIt, SQLite FTS5, NumPy, local hashed-LSI embeddings |
| Local document generation | Extractive sentence retrieval by default; optional Ollama with an installed local weights model |
| Cloud generation | Gemini-compatible Pydantic AI models configured with `GOOGLE_API_KEY` |
| Web search and fetch | DuckDuckGo Search (`ddgs`) and Trafilatura-backed HTML/PDF fetching |
| Privacy | Local Presidio-style recognizers plus configurable literal private terms |
| Optional tracing | LangSmith metadata-only tracing |
| Frontend | Next.js 15, React 19, TypeScript 5, Tailwind CSS 3 |
| 3D and motion | React Three Fiber, Three.js, Drei, Framerate-aware canvas rendering, Framer Motion |

## Repository layout

```text
simple_agent/
  api.py                 FastAPI streaming and workspace API host
  cli.py                 Standalone command-line research entry point
  main.py                Gradio interface
  research_agent.py      Shared async public research entry point
  research/
    pipeline.py          Standalone research pipeline
    workflow.py          Project-run LangGraph workflow
    workspace_api.py     Project, folder, document, run, and report endpoints
    workspace_db.py      SQLite migrations and project-scoped persistence
    documents.py         Upload parsing, redaction, indexing, and document retrieval
    llm.py               Pydantic AI model adapters
    search.py            Search provider
    fetch.py             Page and PDF fetching
    citations.py         Citation and quote validation
    privacy.py           Outbound privacy protection
  web/
    app/                 Next.js routes and pages
    components/          Studio, workspace, report, and 3D scene components
    types/               Shared browser API types
  tests/                 API, document, privacy, research, and workspace tests
```

## Entry points

- `npm run dev` in `simple_agent` launches the Next.js development server and a loopback Uvicorn worker.
- `python main.py` launches the Gradio interface on `127.0.0.1:7860`.
- `python cli.py "QUESTION"` runs the standalone research pipeline.
- `uvicorn api:app --host 127.0.0.1 --port 8000` starts the API independently.

## Storage

By default, local project state is stored outside the frontend in `.fieldnote/`:

- `workspace.sqlite`: projects, folders, documents, runs, events, reports, and import receipts
- `graph.sqlite`: LangGraph checkpoints
- `originals/`: original uploaded document bytes

Set `FIELDNOTE_DATA_DIR` to use another directory outside `simple_agent/web/`.

## Development checks

```powershell
cd D:\Deepresearch_agent\simple_agent
.\.venv\Scripts\python -m pytest tests -q
.\.venv\Scripts\python -m research.evaluate
npm --prefix web run typecheck
npm --prefix web run build
```
