# Fieldnote · Deep Research Agent

Fieldnote is a single-user research workspace for investigating a question against your own documents, the public web, or both. Organize sources in project folders, review a research plan, and open a finding’s citation to inspect the passage behind it. The Next.js studio includes a React Three Fiber violet-indigo particle wave, translucent floating evidence cards, prompt-reactive motion, cursor-lit 3D research starters, and a no-WebGL fallback. Motion follows the profile and operating-system preferences, and the source graph remains a separate report view.

[Desktop studio](docs/screenshots/studio-desktop.png) · [Mobile studio](docs/screenshots/studio-mobile.png) · [Project review](docs/screenshots/project-review.png)

## Run locally on Windows

From PowerShell, install the Python and frontend dependencies once. The launcher expects the virtual environment under `simple_agent/.venv`.

```powershell
cd D:\Deepresearch_agent\simple_agent
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix web install
```

Start the application from the same directory each time:

```powershell
npm run dev
```

Open [localhost:3000](http://localhost:3000). This command starts Next.js on port 3000 and Uvicorn on an available loopback port. Keep the terminal open while using the studio. Press `Ctrl+C` to stop both. If port 3000 is occupied by a previous Fieldnote session, stop that session before restarting. To use an independently managed API, set `RESEARCH_API_URL` in the launching terminal.

## Try a document comparison

1. Open **Projects**, create a project and a folder, and attach two annual reports. Upload text-based PDFs, `.md`, or UTF-8 `.txt` files. Files attached in the composer become the selected sources. Uploading to the library stores files in the chosen folder without changing that selection. Wait for each document to show **ready**. Each file can be up to 8 MiB. PDFs can have up to 160 pages. Scanned pages need OCR before upload.
2. Select **Files only**, choose the folder, and decide whether to include nested folders or select individual documents. Ask a concrete question such as “How did production guidance change between the two reports?” The default extractive provider runs this workflow locally without an API key.
3. Select **Quick** to start immediately or **Deep** to edit the proposed angles and source scope before approval. A project run has its own URL. Reopen it after a refresh or restart to see the saved state.
4. Open the completed report and select a citation. The evidence inspector loads the indexed page or section. Check the quoted words in context, particularly when the report flags conflicting figures. Export the report as Markdown from the reader.

| Project source mode | Evidence available to the run | Provider behavior |
| --- | --- | --- |
| Files only | Selected project documents | Local embeddings and local document analysis by default. Web search and fetching are skipped. |
| Web only | Public search results and fetched pages | Uses `ddgs`, the web fetcher, and the configured Gemini models. |
| Files + web | Selected documents and web research on the approved question and angles | Web searches use the question and angles. Sending sanitized document passages to Gemini requires selecting **Allow sanitized passages in cloud generation** for that run. |

## Configuration and data handling

### Resume a project run

In **Deep** mode, open the run to edit its angles, source mode, folder, or selected files before approving. You can also cancel at review. The run URL and project history both reopen the saved timeline. Approval and cancellation at review record a UTC decision time. A completed run opens its report inline. **Quick** mode follows the same research stages and skips review.

To resume after restarting Fieldnote, use the same workspace data directory and one API worker. The worker continues independently when you close the browser. Cancellation takes effect at a stage boundary, so a provider request already in flight can finish.

In a completed project report, select a citation to see its source and the findings that cite it. **Quote matched** means the quoted characters occur together in the supplied passage or web snippet. A finding without that match is labeled weak. **Claims to reconcile** shows potentially inconsistent figures or directions with both citations and available publication dates. Compare the periods and definitions before treating a difference as a contradiction.

For Gemini-backed analysis, set `GOOGLE_API_KEY` in `simple_agent/.env`. The local document provider defaults to `extractive`, which selects relevant sentences. To use a generative model locally, start Ollama with installed local weights and set the following in `.env`, substituting your installed model tag:

```dotenv
FIELDNOTE_LOCAL_PROVIDER=ollama
FIELDNOTE_OLLAMA_MODEL=llama3.2:latest
```

The adapter checks the model metadata on the loopback Ollama service before sending passages. Cloud-backed Ollama entries fail the local-weights check.

| Setting | Purpose |
| --- | --- |
| `FIELDNOTE_DATA_DIR` | Workspace storage directory. Defaults to `.fieldnote/` outside `web/`. |
| `FIELDNOTE_PRIVATE_TERMS` | Extra literal terms to redact, expressed as a JSON object such as `{"PERSON":["Example Person"]}`. |
| `FIELDNOTE_WEB_DOMAINS` | Optional comma-separated domain allowlist for web fetching. Each redirect destination is checked. |
| `FIELDNOTE_LANGSMITH_TRACING` | Set to `true` to send metadata-only run traces to LangSmith. Defaults to `false`. |
| `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | LangSmith credentials and destination project, used only when tracing is enabled. |
| `RESEARCH_PRIMARY_MODEL`, `RESEARCH_FALLBACK_MODEL` | Override the Gemini model names. |
| `RESEARCH_NUM_ANGLES`, `RESEARCH_FETCH_TOP_N`, `RESEARCH_MAX_CONTENT_CHARS` | Tune the standalone web plan and reading budgets. Additional search, timeout, and concurrency settings are in [config.py](research/config.py). |

LangSmith tracing is off by default. When enabled, it records only the source mode, depth, workflow phase, and outcome; graph state, user questions, document passages, and report text are not included. LangGraph's automatic tracing remains disabled while the graph executes.

The API applies local recognizers for common email, phone, national ID, payment, API-key, and credential patterns. Redacted document excerpts are labeled. Unusual identifier formats, unconfigured names, and sensitive facts can escape detection. Uploaded originals retain their original contents.

| Local data | Location and lifecycle |
| --- | --- |
| Projects, folders, indexed passages, decisions, events, reports | `.fieldnote/workspace.sqlite` |
| LangGraph checkpoints | `.fieldnote/graph.sqlite`, keyed by run ID. Use one local API worker for recovery. |
| Original files | `.fieldnote/originals/`, under generated storage keys. Deleting a document removes its original and searchable passages. Previously saved findings, checkpoints, and exported copies can still contain sanitized material. |
| Browser studio history | Stored in the browser. **Import browser reports** copies these reports into a project. The bundled examples remain available in the studio library. |

## Privacy boundaries

The studio, API, and Gradio interface run on loopback. This installation supports one local user. Keep it off shared reverse proxies and tunnels. A shared deployment requires authentication and per-resource ownership checks before exposure.

Hybrid searches use the sanitized question and approved angles. With cloud document generation enabled, the model receives relevant redacted passages and short citation labels. Filenames, storage keys and project citation URLs stay local. The default extractive provider and optional local Ollama weights support files-only runs. A provider configuration error stops local generation.

Privacy detection uses local patterns for common email addresses, telephone numbers, payment-card numbers, selected national IDs, credential assignments, private keys, common API-key prefixes and JWTs. Configure additional literal identifiers with `FIELDNOTE_PRIVATE_TERMS`. Invalid recognizer configuration stops research requests. Names, addresses, uncommon national IDs, encoded or split secrets and facts that identify someone indirectly can escape detection. Review sensitive reports before sharing. Original downloads contain the uploaded bytes. Existing exports and backups retain their contents.

## Manage a project library

In the Research studio composer, choose **Attach files** or **Attach folder** to open your computer’s picker. Selected documents are saved into a local project, shown with their indexing status, and can be researched with **Files only** or **Files + web**. Folder uploads preserve nested folders. Local document research supports text-based PDF, Markdown, and UTF-8 plain text; it does not accept images or Office documents.

Drop files onto the project composer to attach them to the next question, or onto the document library to store them for later. Both areas also have keyboard-accessible file and folder pickers; selecting a folder preserves its nested folder structure inside the current project folder. Upload up to 60 files per batch. Only text-based PDF, Markdown, and UTF-8 plain text are accepted (not images or Office documents). The operating-system picker can select files from locations such as Downloads, but the app cannot browse your PC until you choose files or a folder. The source selector shows the folder, whether subfolders are included, and the selected documents. With no individual documents selected, a file-enabled run searches ready documents in the chosen folder scope.

Search the library by name to find a folder, file, or report. Use its edit control to rename it or move it within the project. Removing a folder moves its direct contents to its parent. Removing a document also disables its live citation preview in existing reports. Deleting a project removes its workspace records and graph threads.

Use **Import browser reports** in each destination project where you want your browser history. Importing again picks up new reports and skips ones already imported there, including copies you subsequently deleted. The browser retains the original history.

If manually starting Uvicorn on port 8000 gives `[WinError 10013]`, start Fieldnote with `npm run dev` from the directory containing this README. With the default configuration, the launcher picks an available API port and prints both addresses. Use the studio address on port 3000 in your browser.

## Standalone web research

The **Research studio** composer, Gradio app, and CLI support stock tickers and free-text web questions. Their pipeline detects intent, performs discovery, plans research angles, searches and reads in parallel, validates evidence, and synthesizes a report. Stock research includes a filings angle. Reports can include takeaways, risks, conflicting accounts, open questions, limitations, and coverage statistics. Search throttling, paywalls, and JavaScript-only pages can limit coverage.

```powershell
.\.venv\Scripts\python main.py
.\.venv\Scripts\python cli.py "NVDA" --out reports/nvda.md --json reports/nvda.json
```

Run either command separately. Gradio serves its UI on [localhost:7860](http://127.0.0.1:7860). The CLI also accepts `--angles` and `--quiet`.

## Tests and evaluation

```powershell
.\.venv\Scripts\python -m pytest tests -q
.\.venv\Scripts\python -m research.evaluate
npm --prefix web run typecheck
npm --prefix web run build
```

The offline evaluation runs without credentials in a temporary workspace. It reports retrieval recall@3, citation validity, exact quote matches, abstention, duration and fixture provider usage. Add `--embedding local` to benchmark the production embedding implementation against the same PDFs and text. Open **Run diagnostics** on a project run for stage timings, search retries, model calls and guardrail counts. Metric definitions are in the [project study guide](PROJECT_STUDY_GUIDE.md).

## Project layout

| Path | Responsibility |
| --- | --- |
| [api.py](api.py) | FastAPI application, SSE research route, loopback middleware, and workspace router |
| [research_agent.py](research_agent.py) | Shared async standalone research entry point |
| [research/pipeline.py](research/pipeline.py) | Standalone web discovery and report pipeline |
| [research/workflow.py](research/workflow.py) | Project-run LangGraph nodes, interrupts, and recovery |
| [research/workspace_api.py](research/workspace_api.py) | Projects, folders, documents, reports, runs, events, and decisions |
| [research/documents.py](research/documents.py) | Parsing, privacy redaction, chunking, embeddings, and retrieval |
| [research/evaluate.py](research/evaluate.py) | Offline retrieval and citation benchmark |
| [web/app](web/app) | Next.js routes and application shell |
| [web/components](web/components) | Studio, project workspace, report reader, source graph, and terrain |

For a top-level summary, see [stack.md](../stack.md) and [docs.md](../docs.md).
