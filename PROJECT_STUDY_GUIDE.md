# Fieldnote project study guide

Follow one question through Fieldnote: **How did production guidance change between two annual reports?** You can answer it with local documents, inspect the evidence, then run it again with web sources. For installation and the one-terminal startup command, use the [README](README.md).

## Start at the entry point

| Where the question starts | What happens next |
| --- | --- |
| **Projects** in the Next.js studio | FastAPI creates a project-scoped run. A background worker executes a checkpointed LangGraph workflow. Files, human review, and restart recovery are available here. |
| **Research studio** composer | Next.js proxies `POST /api/research` to FastAPI. The browser reads server-sent progress events and saves completed reports in its local library. |
| **Gradio** or **CLI** | Gradio consumes the asynchronous research stream. The CLI calls the standalone web pipeline and can write Markdown and JSON. |

A *research angle* is one part of a question, such as production targets or demand assumptions. A *passage* is a searchable piece of a document. An *evidence item* carries a finding, its source IDs, an optional supporting quote, and verification metadata. These relationships allow the reader to trace a claim back to the material the analyst received. [Research models](research/models.py)

## Phase 1 — Give documents a durable home

Create a project, add an **Annual reports** folder, and upload two text-based PDFs. The workspace API validates the project and folder relationship before the ingestion code writes an original under a generated key. The database stores the display name separately. A document progresses through `queued`, `parsing`, and `indexing` to `ready` or `failed`.

The PDF parser records the page number. Markdown headings identify sections, and plain text receives a section identifier. Before indexing, Fieldnote redacts recognized sensitive data and splits the text into overlapping chunks. Each indexed chunk carries its document ID, version, location, text offsets, and vector. Use the document status and error message to distinguish an encrypted file, a corrupt file, and one requiring OCR. [Document ingestion](research/documents.py)

Workspace migrations and project-scoped lookups live in [workspace_db.py](research/workspace_db.py). The [workspace API](research/workspace_api.py) implements folder organization, uploads, reports, run history, and review actions. A project ID travels with each resource lookup. The tests exercise attempts to open resources from a different project and the effect of deleting a source on its citation preview. [Document tests](tests/test_documents.py) · [Workspace flow tests](tests/test_workspace_flow.py)

### Trace an attachment through the workspace

1. Drop a Markdown file on the project composer. Its upload response supplies the document ID that the composer adds to the source selection. Upload a second file through the library. Both appear in the library, but only the first is selected for the next run.
2. Move the second file into a child folder. Clear the individual file selection and toggle **Include subfolders** to compare the scope. The API checks explicit document IDs against the project and folder when a run starts and when a reviewer changes its scope.
3. Inspect the ingestion limits when diagnosing a failed upload. Each file is limited to 8 MiB, 400,000 extracted characters and 900 chunks. PDFs also have a 160-page limit and a 25-second parser deadline. A PDF with no readable text needs OCR. In a mixed PDF, extraction skips pages without text and preserves the original page numbers for readable pages.
4. Import a browser report twice into the same project, then find it by title. Workspace schema version 2 stores each import receipt separately from its report. Existing imported reports are registered during migration. Deleting an imported copy keeps its receipt, so a later import leaves that deletion in effect.

## Phase 2 — Retrieve evidence for the question

Choose **Files only**, select the folder, and submit the example question. Retrieval-augmented generation (RAG) supplies relevant source text to the answer stage. Fieldnote implements it in three steps:

1. **Restrict the search space.** Resolve ready documents within the project, selected folder, nested-folder setting, and optional document selection. The same question can retrieve different evidence when its scope changes.
2. **Rank passages.** SQLite FTS5 finds lexical matches. A local NumPy index represents term frequencies in fixed-size hashed vectors and projects them onto topics derived from the scoped corpus. The retriever combines the ranked candidates, removes duplicate passages, and fits the selection into a context budget.
3. **Attach evidence to the answer.** The default extractive provider selects relevant sentences. Ollama and explicitly enabled cloud document generation can produce typed findings. The workflow validates source IDs and checks document quotes against the retrieved passage. Source metadata carries the page or section into the final report. [Retrieval implementation](research/documents.py) · [Document analysis and validation](research/workflow.py)

In **Files + web**, the worker also searches the approved question and angles. The web path ranks primary sources, reads HTML and PDF pages, and analyzes angles concurrently. File text stays out of web search construction. A report can surface disagreeing claims and their citations. A quote match establishes that words appear in the cited material. Assessing whether they support the conclusion still requires reading them in context. [Search](research/search.py) · [Fetching](research/fetch.py) · [Citation checks](research/citations.py)

The local embedding model is `local-hashed-lsi-v1`. Retrieval defaults to eight passages and 9,000 characters, skips overlapping offsets in the same section, and bounds the scoped vector search at 20,000 chunks. Web analysis freezes each angle’s ranked source list and text window before calling its provider. The citation validator checks that window, including the supplied snippet. A stitched, approximate, or absent quote cannot earn the exact-match label. The evidence inspector uses the saved findings to show which claims cite a source.

## Phase 3 — Pause a run and return to it

A *checkpoint* records graph state so work can resume later. A *human-in-the-loop interrupt* pauses the graph for a decision. Start a **Deep** project run, edit a proposed angle, and change the document selection before approving. **Quick** runs go directly from planning to retrieval.

```text
classify → plan → review (deep runs) → retrieve/search → analyze → validate → synthesize → save
```

Project classification and the initial angles use local heuristics. LangGraph carries the question, source configuration, angles, evidence references, and report state between nodes. Web analysis reuses the existing research engine. Model calls that need a structured answer use the research schemas. [Graph nodes and routing](research/workflow.py) · [Pydantic AI adapters](research/llm.py)

The API saves a run ID before scheduling work. A deep run enters `awaiting_review` at the interrupt. Approval records the decision and queues that same run for resumption. The run ID identifies its SQLite checkpoint and its final report. The UI polls the saved timeline. Closing a tab leaves the worker running, and a paused review can be reopened after a backend restart. The API also exposes a project-scoped event stream. [Run endpoints](research/workspace_api.py) · [Project UI](web/components/Workspace.tsx)

For the single-question **Research studio**, follow [research_agent.py](research_agent.py) into [pipeline.py](research/pipeline.py). `deep_research()` is an async generator: it yields progress while search and model calls are in flight, then yields the final report. This pipeline performs a discovery search before planning, uses bounded parallel searches and fetches per angle, and has fallback planning and synthesis paths. [FastAPI streaming endpoint](api.py) · [Web research tests](tests/test_research.py)

Graph transitions use synchronous SQLite checkpoints, and each stage checks a 1 MiB JSON state budget before handing its result to the next stage. The review interrupt runs in its own node. On approval the worker resumes that checkpoint with the saved decision. The API serializes concurrent decisions, accepts an identical retry, and returns HTTP 409 for a conflicting decision. Progress consumers can resume the event stream with `Last-Event-ID` or `?after=<sequence>`. A process interruption during an external request can cause that stage to repeat on recovery. The report and completed status commit together. [LangGraph interrupt semantics](https://docs.langchain.com/oss/python/langgraph/interrupts)

LangSmith run tracing is optional and disabled by default. Setting `FIELDNOTE_LANGSMITH_TRACING=true` with `LANGSMITH_API_KEY` sends only workflow mode, depth, phase, and outcome; graph state and user content stay local. Automatic LangGraph tracing remains off during execution.

## Phase 4 — Inspect quality and measure changes

Open a project report’s **Evidence** tab and select a document citation. The reader requests the current indexed passage using the project, document, and chunk IDs. Deleting that source makes the live preview unavailable. The report and any prior Markdown export can retain the earlier finding. The **Graph** tab visualizes the report’s source registry. The studio’s procedural Three.js 3D terrain renders on demand with lavender contour lines, atmospheric fog, mobile resolution capping, offscreen pause, and a 2D canvas fallback when WebGL is unavailable; it responds to desktop pointer movement and honors both the profile and system reduced-motion settings. [Report reader](web/components/AgentHUD.tsx) · [Source graph](web/components/Scene.tsx) · [Terrain](web/components/Terrain.tsx)

The report shows evidence coverage, source mix, matching quotes, and figures to reconcile. Run events record stage timings. Usage statistics include searches, retries, model calls, and input/output tokens when supplied by the provider.

```powershell
.\.venv\Scripts\python -m research.evaluate
.\.venv\Scripts\python -m pytest tests -q
```

| Evaluation output | How to interpret it |
| --- | --- |
| `recall_at_k` | Fraction of expected document/page pairs retrieved in the first three results. Inspect the per-question output to locate a missed page. |
| `citation_validity` | Fraction of generated fixture claims that pass the benchmark’s citation-ID check. |
| `quote_match_rate` | Fraction of fixture claims with a verified quote found in the cited passage. |
| `unsupported_abstention` | Fraction of unsupported questions whose validated answer contains zero findings. The fixture search returns an unrelated candidate even for the unsupported question. |
| `seconds` | Elapsed time for this benchmark run, including fixture setup. |

The benchmark indexes two synthetic PDFs and a Markdown fixture in a temporary database. Its default embedding provider uses a fixed concept vocabulary. Pass `--embedding local` to exercise Fieldnote’s normal embeddings on the same fixtures. The search provider returns a synthetic bulletin and the model returns independently authored claims and quotes. The JSON includes per-question results, raw denominators, provider names and usage. The fixture provider counts whitespace-separated words as tokens. Wall time varies by machine. [Evaluation fixtures and metrics](research/evaluate.py)

Open **Run diagnostics** in a project run for stage-attempt durations, search attempts, retry rounds, model calls, reported tokens and privacy detections by category. A resumed stage can contribute another attempt. Token counts are null until a provider supplies them. The project-scoped `GET /api/workspace/projects/{project}/runs/{run}/diagnostics` endpoint returns timings and counters only. Configured private-term categories are grouped under `CUSTOM`. Pre-upgrade runs may have no recorded stage measurements.

## Trace the privacy boundary

The original file retains its contents in `.fieldnote/originals/`. Redaction is applied to extracted text before embedding. Model and search adapters apply the policy at their outbound boundaries. The file evidence inspector labels redacted passages. A private document can be analyzed locally with the default extractive provider or an installed Ollama weights model. Cloud document generation requires an explicit setting for that run.

The recognizers cover common email, phone, payment, national ID, and credential patterns. `FIELDNOTE_PRIVATE_TERMS` extends them with literal terms. An invalid recognizer configuration fails closed. Identifiers outside those patterns can escape detection. When changing a provider, inspect the exact outbound payload with synthetic private values. Repeat the check for persisted reports, exports, events, diagnostics, and checkpoints. [Privacy implementation](research/privacy.py) · [Provider boundary tests](tests/test_privacy_boundaries.py)

## A hands-on exercise

For a boundary regression check, run `python -m pytest tests/test_privacy_boundaries.py tests/test_workspace_flow.py tests/test_api.py tests/test_documents.py -q` in the virtual environment. These tests exercise both settings of cloud document consent. They inspect captured model and search requests, saved reports, decoded checkpoints, exports, progress events and logs. They also exercise project isolation, unsafe files, deleted citations and domain checks on redirects. The recognizers run locally. Typed placeholders describe the detection category, and a quote match is evaluated against the sanitized passage. [Presidio recognizer reference](https://presidio.dataprivacystack.org/analyzer/) · [OWASP prompt injection prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

Put a sentence in each of two text files: “Cobalt production guidance is 120 tonnes” in the first and “Cobalt production guidance is 160 tonnes” in the second. Index both, compare their guidance, and open the supporting passages. Repeat with only one document selected. Then run the same two-file comparison in Deep mode, close the browser at review, and return via the run URL. This exercises retrieval scope, citation lookup, and durable review using evidence you can verify yourself.
