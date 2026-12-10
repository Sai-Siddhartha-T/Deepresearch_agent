# Fieldnote: Build and Study Guide

This guide explains how to build, run, and study the Fieldnote project from
source. It follows the repository's real entry points and current directory
layout. For the shortest startup instructions, use [README.md](README.md).

The project has two integrated research modes:

- **Standalone web research**: a stock ticker or question is searched, analyzed,
  and converted into a cited Markdown report.
- **Project research**: documents are uploaded to a project, indexed locally,
  and researched with optional web sources and human review.

## 1. Understand the architecture

Before changing code, learn the major runtime boundaries:

| Component | Location | Responsibility |
| --- | --- | --- |
| Next.js studio | [web/](web/) | Browser UI, SSE consumption, project controls, and API proxies |
| FastAPI server | [api.py](api.py) | Loopback middleware, standalone research SSE, and workspace routes |
| Standalone entry point | [research_agent.py](research_agent.py) | Shared async orchestration used by the API, Gradio, and CLI |
| Standalone pipeline | [research/pipeline.py](research/pipeline.py) | Discovery, planning, search, fetch, analysis, validation, and synthesis |
| Project workflow | [research/workflow.py](research/workflow.py) | LangGraph stages, human review, recovery, and report generation |
| Workspace API | [research/workspace_api.py](research/workspace_api.py) | Projects, folders, documents, runs, reports, events, and decisions |
| Document store | [research/documents.py](research/documents.py) | Parsing, redaction, chunking, embeddings, indexing, and retrieval |
| SQLite store | [research/workspace_db.py](research/workspace_db.py) | Projects and checkpointed workspace persistence |
| Pydantic AI adapters | [research/llm.py](research/llm.py) | Typed model calls and provider fallback |

```text
Browser
  |
  | Next.js /api/research or /api/workspace/*
  v
Next.js route handlers
  |
  | HTTP to loopback FastAPI
  v
FastAPI
  +--> Standalone ResearchPipeline
  +--> Project LangGraph workflow
             |
             +--> SQLite workspace
             +--> Indexed documents
             +--> Search and fetch providers
             +--> Model provider
```

## 2. Prepare the Windows environment

Requirements:

- Windows PowerShell
- Python 3.12
- Node.js and npm
- A modern browser
- Optional: `GOOGLE_API_KEY` for Gemini-backed web or document generation
- Optional: Ollama for local document generation

Open PowerShell in the repository:

```powershell
cd D:\Deepresearch_agent\simple_agent
```

Create and activate the Python environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Install the frontend dependencies:

```powershell
npm --prefix web install
```

If script execution is disabled, activate through Command Prompt:

```cmd
.venv\Scripts\activate.bat
```

No API key is required for local Files-only research. The default provider
extracts relevant sentences instead of calling a remote model.

## 3. Configure optional services

Copy [.env.example](.env.example) to `.env` in `simple_agent/`:

```powershell
Copy-Item .env.example .env
```

For Gemini-backed web research or cloud document generation:

```dotenv
GOOGLE_API_KEY=your-key
RESEARCH_PRIMARY_MODEL=gemini-3.5-flash-lite
RESEARCH_FALLBACK_MODEL=gemini-3.1-flash-lite
```

For local Ollama document generation:

```dotenv
FIELDNOTE_LOCAL_PROVIDER=ollama
FIELDNOTE_OLLAMA_MODEL=llama3.2:latest
```

Start Ollama before running a project, and confirm that the model is available
locally. Cloud document generation is also controlled by the **Allow sanitized
passages in cloud generation** setting on the individual project run.

Useful storage and privacy settings:

```dotenv
FIELDNOTE_DATA_DIR=.fieldnote
FIELDNOTE_PRIVATE_TERMS={"PERSON":["Example Person"]}
FIELDNOTE_WEB_DOMAINS=example.org,example.com
FIELDNOTE_LANGSMITH_TRACING=false
LANGSMITH_PROJECT=Fieldnote
```

`FIELDNOTE_DATA_DIR` must point outside `web/`. The default workspace is
`simple_agent/.fieldnote/`.

## 4. Start the application

Run both the Next.js studio and FastAPI from one terminal:

```powershell
cd D:\Deepresearch_agent\simple_agent
npm run dev
```

The launcher:

1. Checks port 3000.
2. Finds an available loopback port for FastAPI.
3. Starts Uvicorn.
4. Starts Next.js.
5. Stops both processes when `Ctrl+C` is pressed.

Open [http://localhost:3000](http://localhost:3000).

To manage Uvicorn yourself:

```powershell
.\.venv\Scripts\python -m uvicorn api:app --host 127.0.0.1 --port 8000
npm --prefix web run dev
```

Set `RESEARCH_API_URL=http://127.0.0.1:8000` in the terminal that starts Next.js
when using a separately managed API.

## 5. Build the standalone research path

The standalone path is a useful first implementation to study because it is
smaller than the project workflow.

The request flow is:

```text
Research studio / Gradio / CLI
  -> research_agent.deep_research()
  -> ResearchPipeline.run()
  -> classify -> discover -> plan -> search -> fetch -> analyze -> validate -> synthesize
```

Start with the CLI, which bypasses browser streaming:

```powershell
.\.venv\Scripts\python cli.py "NVDA" --out reports/nvda-study.md --json reports/nvda-study.json
```

The pipeline entry points are:

- [cli.py](cli.py): argument parsing and report files
- [main.py](main.py): Gradio interface
- [research_agent.py](research_agent.py): async progress/report generator
- [research/pipeline.py](research/pipeline.py): staged web research
- [research/search.py](research/search.py): DuckDuckGo search
- [research/fetch.py](research/fetch.py): HTML and PDF reading
- [research/citations.py](research/citations.py): quote and source validation
- [research/render.py](research/render.py): Markdown rendering

Try Quick and Deep budgets in the UI. Quick mode uses fewer discovery results,
angles, fetched sources, and content characters. Deep mode uses the settings
from [research/config.py](research/config.py).

To tune the standalone pipeline through `.env`, use:

```dotenv
RESEARCH_NUM_ANGLES=4
RESEARCH_DISCOVERY_RESULTS=8
RESEARCH_RESULTS_PER_ANGLE=6
RESEARCH_FETCH_TOP_N=3
RESEARCH_MAX_CONTENT_CHARS=6000
RESEARCH_PAGE_TIMEOUT=15
RESEARCH_SEARCH_TIMEOUT=20
RESEARCH_MAX_PARALLEL_ANGLES=4
```

## 6. Build the document ingestion path

The project workflow starts with durable local storage.

### Add a project and folder

1. Open **Projects** in the Next.js studio.
2. Create a project.
3. Create a folder beneath the project.
4. Upload text-based PDF, Markdown, or UTF-8 text files.

The limits are:

- 8 MiB per file
- 400,000 extracted characters
- 900 indexed chunks
- 160 pages per PDF
- 25 seconds for PDF parsing
- 60 files per browser upload batch

Scanned PDFs are not automatically OCRed.

### Trace document ingestion

Document upload follows this sequence:

```text
multipart upload
  -> workspace API validation
  -> original stored under a generated key
  -> queued state
  -> parser extracts text and locations
  -> privacy redaction
  -> overlap-based chunking
  -> local embeddings
  -> ready or failed state
```

Study [research/documents.py](research/documents.py) for:

- PDF page extraction
- Markdown heading extraction
- Text offsets and section locations
- Sensitive-data redaction
- Chunk limits
- SQLite FTS indexing
- Local hashed-LSI embeddings

Study [research/workspace_db.py](research/workspace_db.py) for schema migrations
and project-scoped access. The database also prevents resources from another
project from being selected or opened.

## 7. Build and study document retrieval

When a project run starts, the selected source scope is resolved before
retrieval:

1. Select the project and folder.
2. Decide whether nested folders are included.
3. Optionally select individual documents.
4. Confirm that selected documents are ready.
5. Run Files-only or Files + web research.

The local retriever combines:

- SQLite FTS5 lexical ranking
- Fixed-size hashed term vectors
- LSI-style topic projection
- Candidate deduplication
- Passage and character budgets

The default passage budget is eight passages and 9,000 characters. The local
embedding implementation is named `local-hashed-lsi-v1`.

For Files-only research, the default document provider selects relevant sentences.
For local Ollama generation, it calls the installed weights model. For Gemini
generation, the run must explicitly allow sanitized document passages.

Study [research/workflow.py](research/workflow.py) alongside
[research/documents.py](research/documents.py) to follow a question from source
selection to a cited finding.

## 8. Build the project run workflow

Project runs use LangGraph checkpointing and a human-in-the-loop review stage:

```text
classify
  -> plan
  -> review interrupt (Deep mode)
  -> retrieve or search
  -> analyze
  -> validate
  -> synthesize
  -> save
```

Follow these steps:

1. Submit a Deep project run.
2. Inspect the proposed research angles.
3. Change the source mode, folder, or selected documents.
4. Approve or cancel the run.
5. Poll the run timeline or reopen the run URL.
6. Open the completed report.
7. Select a citation and inspect the live indexed passage.

The API saves a run ID before scheduling its worker. Approval resumes the same
SQLite checkpoint, so a browser tab can be closed during a run. A process
interruption during an external request can cause that stage to repeat during
recovery.

Study [research/workspace_api.py](research/workspace_api.py) for endpoints and
[web/components/Workspace.tsx](web/components/Workspace.tsx) for browser
polling and review controls.

## 9. Trace the standalone FastAPI streaming path

The standalone API endpoint is [api.py](api.py). Its flow is:

```text
POST /api/research
  -> redact and validate the question
  -> deep_research()
  -> progress SSE events
  -> report SSE event
```

The Next.js proxy is [web/app/api/research/route.ts](web/app/api/research/route.ts).
The browser state machine is [web/components/ResearchApp.tsx](web/components/ResearchApp.tsx).

For a report, the API sends a Markdown string and source metadata. It does not
send only one JSON response because progress and the final report are streamed
as Server-Sent Events.

## 10. Trace the Next.js interface

Start with [web/app/page.tsx](web/app/page.tsx), then follow:

| File | Purpose |
| --- | --- |
| [web/components/ResearchApp.tsx](web/components/ResearchApp.tsx) | Research composer, SSE state, and browser report library |
| [web/components/Workspace.tsx](web/components/Workspace.tsx) | Projects, folders, uploads, review, and project reports |
| [web/components/AgentHUD.tsx](web/components/AgentHUD.tsx) | Report reader, evidence filters, citation inspector, and export |
| [web/components/Scene.tsx](web/components/Scene.tsx) | Source constellation |
| [web/components/Terrain.tsx](web/components/Terrain.tsx) | Procedural 3D terrain |
| [web/components/SpatialScene.tsx](web/components/SpatialScene.tsx) | Scene composition |
| [web/types/research.ts](web/types/research.ts) | Browser event and report types |
| [web/app/api/local.ts](web/app/api/local.ts) | Loopback API URL validation |

The UI is intentionally local-only. Next.js proxies loopback requests to FastAPI,
and browser reports remain in browser storage until imported into a project.

## 11. Verify privacy and citation boundaries

Privacy is enforced at several stages:

1. Uploaded text is redacted before indexing.
2. Search and model requests receive redacted content.
3. Reports and event payloads are sanitized where appropriate.
4. Original uploads retain their original bytes.
5. Live evidence labels redacted document passages.

Common recognizer categories include email, phone, payment card, national ID,
credential assignments, private keys, API-key prefixes, and JWTs.

Configure extra literal values with:

```dotenv
FIELDNOTE_PRIVATE_TERMS={"PERSON":["Example Person"],"CLIENT":["Example Co"]}
```

Invalid recognizer configuration fails closed. No recognizer can detect every
name, address, fact, encoded secret, or split identifier, so sensitive reports
should still be reviewed before sharing.

See [research/privacy.py](research/privacy.py) and
[tests/test_privacy_boundaries.py](tests/test_privacy_boundaries.py).

## 12. Run the test suite

Run focused tests while developing:

```powershell
.\.venv\Scripts\python -m pytest tests/test_documents.py -q
.\.venv\Scripts\python -m pytest tests/test_workspace_flow.py -q
.\.venv\Scripts\python -m pytest tests/test_research.py -q
.\.venv\Scripts\python -m pytest tests/test_privacy_boundaries.py -q
```

Run the complete backend suite:

```powershell
.\.venv\Scripts\python -m pytest tests -q
```

Run the frontend checks:

```powershell
npm --prefix web run typecheck
npm --prefix web run build
```

Run the offline benchmark:

```powershell
.\.venv\Scripts\python -m research.evaluate
```

Add `--embedding local` to exercise Fieldnote's production local embeddings:

```powershell
.\.venv\Scripts\python -m research.evaluate --embedding local
```

The benchmark reports:

| Metric | Meaning |
| --- | --- |
| `recall_at_k` | Expected document/page pairs found among the top three results |
| `citation_validity` | Generated claims that use a valid citation ID |
| `quote_match_rate` | Claims whose quoted text exists in the cited passage |
| `unsupported_abstention` | Unsupported questions that produce zero findings |
| `seconds` | Total benchmark wall time |

## 13. Practice with one complete question

Create two short text files:

- `report-2024.txt`: `Cobalt production guidance is 120 tonnes`
- `report-2025.txt`: `Cobalt production guidance is 160 tonnes`

Then:

1. Create a project named `Guidance comparison`.
2. Create an `Annual reports` folder.
3. Upload both text files.
4. Wait until both documents are ready.
5. Choose **Files only**.
6. Select the folder.
7. Ask: `How did production guidance change between the two reports?`
8. Inspect the returned claims and evidence passages.
9. Start a Deep run and approve the proposed angles.
10. Close and reopen the run URL to confirm checkpoint recovery.
11. Export the completed report as Markdown.

This exercise demonstrates source scoping, retrieval, citation validation,
human review, durable state, and report export.

## 14. Add a feature safely

Use this sequence for changes:

1. Add or update a test that describes the new behavior.
2. Make the smallest Pydantic or data-model change.
3. Update the implementation.
4. Update the API route and response shape.
5. Update the TypeScript types.
6. Update the React component.
7. Run focused tests and the frontend type-check.
8. Run the complete backend suite and production frontend build.
9. Update the README and this guide when setup or behavior changes.

Examples:

- A new project setting belongs in `workspace_db.py`, the workspace API, and
  `Workspace.tsx`.
- A new standalone search budget belongs in `Settings`, `config.py`, and the
  Quick or Deep overrides.
- A new evidence field belongs in `research/models.py`, citation validation,
  `AgentHUD.tsx`, and the report renderer.
- A new privacy category belongs in `privacy.py` and the privacy tests.

## Troubleshooting

### Port 3000 is busy

Stop the previous Fieldnote Next.js process. The launcher refuses to share port
3000 with another instance.

### Uvicorn reports WinError 10013

Use `npm run dev` from `simple_agent`. It asks Windows for an available loopback
port instead of assuming port 8000.

### The Python environment is missing

Create `.venv` and reinstall dependencies:

```powershell
cd D:\Deepresearch_agent\simple_agent
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

### Frontend dependencies are missing

```powershell
npm --prefix web install
```

### The PDF has no readable text

Use OCR outside the application, then upload a text-based PDF or extract the
result to UTF-8 text.

### Document generation fails locally

Check:

- `FIELDNOTE_LOCAL_PROVIDER` is `extractive` or `ollama`
- `FIELDNOTE_OLLAMA_MODEL` names an installed model
- Ollama is running on loopback

### Web or cloud generation is unavailable

Files-only research does not need `GOOGLE_API_KEY`. For Gemini-backed web
research or cloud document generation, configure the key and restart the API.
