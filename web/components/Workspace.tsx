"use client";

import { createPortal } from "react-dom";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  FileText,
  Folder,
  FolderPlus,
  Pencil,
  Plus,
  Upload,
  X,
} from "lucide-react";
import type { NotebookReport, ResearchDepth } from "@/types/research";
import { AgentHUD } from "./AgentHUD";
import styles from "./workspace.module.css";

type Named = { id: string; name: string };
type Item = Named & {
  folder_id?: string | null;
  title?: string;
  status?: string;
  error?: string;
};
type Kind = "folders" | "documents" | "reports";
type Mode = "files" | "hybrid" | "web";
type Scope = {
  document_ids: string[];
  folder_id: string | null;
  include_subfolders: boolean;
};
type Run = {
  id: string;
  folder_id?: string | null;
  query: string;
  status: "queued" | "running" | "awaiting_review" | "completed" | "cancelled" | "failed";
  plan?: string[];
  error?: string;
  config?: Scope & { mode: Mode; depth: ResearchDepth };
  events?: { seq: number; stage: string; elapsed?: number; created: string }[];
  decision?: { action: "approved" | "cancelled"; created: string };
  diagnostics?: {
    stages: {stage: string; seconds: number}[];
    usage: {searches: number; retry_count: number; model_calls: number; input_tokens: number | null; output_tokens: number | null};
    guardrails: Record<string, number>;
  };
};
type Project = Named & {
  folders: Item[];
  documents: Item[];
  reports: Item[];
  runs: Run[];
};

const root = "/api/workspace/projects";
const rootScope: Scope = {
  document_ids: [],
  folder_id: null,
  include_subfolders: true,
};

async function api<T>(url: string, method = "GET", body?: unknown): Promise<T> {
  const multipart = body instanceof FormData;
  const res = await fetch(url, {
    method,
    cache: "no-store",
    headers:
      body !== undefined && !multipart
        ? { "Content-Type": "application/json" }
        : undefined,
    body:
      body === undefined ? undefined : multipart ? body : JSON.stringify(body),
  });
  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = payload?.detail ?? payload?.error;
    throw new Error(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((r: { msg: string }) => r.msg).join(". ")
          : `Workspace request failed (${res.status}).`,
    );
  }
  return payload as T;
}
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : String(error);
const itemName = (item: Item) => item.name || item.title || item.id;

function ancestors(folders: Item[], id: string | null | undefined) {
  const path: Item[] = [];
  const visited = new Set<string>();
  while (id && !visited.has(id)) {
    const folder = folders.find((f) => f.id === id);
    if (!folder) break;
    visited.add(id);
    path.unshift(folder);
    id = folder.folder_id;
  }
  return path;
}

function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={styles.modal}
      aria-label={title}
      onCancel={close}
    >
      <header>
        <h2>{title}</h2>
        <button type="button" aria-label="Close dialog" onClick={close}>
          <X size={18} />
        </button>
      </header>
      {children}
    </dialog>
  );
}

function ScopeSelector({
  project,
  scope,
  onChange,
}: {
  project: Project;
  scope: Scope;
  onChange: (value: Scope) => void;
}) {
  const docs = project.documents.filter(
    (doc) =>
      !scope.folder_id ||
      doc.folder_id === scope.folder_id ||
      (scope.include_subfolders &&
        ancestors(project.folders, doc.folder_id).some(
          (f) => f.id === scope.folder_id,
        )),
  );
  const showDocs =
    scope.folder_id || scope.include_subfolders
      ? docs
      : docs.filter((doc) => !doc.folder_id);
  return (
    <div className={styles.scope}>
      <label>
        Source folder
        <select
          value={scope.folder_id || ""}
          onChange={(e) =>
            onChange({
              ...scope,
              folder_id: e.target.value || null,
              document_ids: [],
            })
          }
        >
          <option value="">Project root</option>
          {project.folders.map((f) => (
            <option key={f.id} value={f.id}>
              {ancestors(project.folders, f.id).map(itemName).join(" / ")}
            </option>
          ))}
        </select>
      </label>
      <label className={styles.check}>
        <input
          type="checkbox"
          checked={scope.include_subfolders}
          onChange={(e) =>
            onChange({
              ...scope,
              include_subfolders: e.target.checked,
              document_ids: [],
            })
          }
        />{" "}
        Include nested folders
      </label>
      {scope.document_ids.length > 0 && (
        <p>
          Attached:{" "}
          {showDocs
            .filter((d) => scope.document_ids.includes(d.id))
            .map(itemName)
            .join(", ")}
        </p>
      )}
      <details>
        <summary>
          Select individual documents (
          {scope.document_ids.length || "all in folder"})
        </summary>
        {!showDocs.length && <p>This folder has no documents in scope.</p>}
        {showDocs.map((d) => (
          <label className={styles.check} key={d.id}>
            <input
              type="checkbox"
              checked={scope.document_ids.includes(d.id)}
              onChange={(e) =>
                onChange({
                  ...scope,
                  document_ids: e.target.checked
                    ? [...scope.document_ids, d.id]
                    : scope.document_ids.filter((id) => id !== d.id),
                })
              }
            />
            {itemName(d)}
          </label>
        ))}
      </details>
    </div>
  );
}

function RunView({
  base,
  id,
  project,
  refresh,
}: {
  base: string;
  id: string;
  project: Project;
  refresh: () => Promise<void>;
}) {
  const [run, setRun] = useState<Run | null>(null);
  const [angles, setAngles] = useState("");
  const [sourceMode, setSourceMode] = useState<Mode>("files");
  const [scope, setScope] = useState<Scope>(rootScope);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [completed, setCompleted] = useState<NotebookReport | null>(null);
  const initialized = useRef(false);
  const reviewed = useRef(false);
  const url = `${base}/runs/${id}`;
  const review = run?.status === "awaiting_review";
  const terminal = ["completed", "failed", "cancelled"].includes(run?.status || "");
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await api<Run>(url);
        if (!active) return;
        setRun(result);
        setError("");
        if (!initialized.current && result.config) {
          initialized.current = true;
          setSourceMode(result.config.mode);
          setScope({
            ...rootScope,
            ...result.config,
            document_ids: result.config.document_ids || [],
          });
        }
        if (!reviewed.current && result.plan?.length) {
          reviewed.current = true;
          setAngles(result.plan.join("\n"));
        }
        if (["completed", "failed", "cancelled"].includes(result.status)) {
          await refresh();
          if (result.status === "completed") {
            try {
              const report = await api<NotebookReport>(base + "/reports/" + id);
              if (active) setCompleted(report);
            } catch (e) {
              if (active) setError(errorText(e));
            }
          }
          return;
        }
      } catch (e) {
        if (active) setError(errorText(e));
      }
      if (active) timer = setTimeout(poll, 1800);
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [url, refresh, base, id]);
  async function act(action: "review" | "cancel") {
    setBusy(true);
    try {
      await api(
        `${url}/${action}`,
        "POST",
        action === "review"
          ? {
              angles: angles
                .split("\n")
                .map((a) => a.trim())
                .filter(Boolean),
              ...scope,
              mode: sourceMode,
              document_ids: sourceMode === "web" ? [] : scope.document_ids,
            }
          : undefined,
      );
      setRun(await api<Run>(url));
      await refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className={styles.panel} aria-label="Research run">
      <header>
        <div>
          <small>Research run</small>
          <h2>{run?.query || "Loading run…"}</h2>
        </div>
        <span role="status" className={styles.tag}>
          {run?.status?.replaceAll("_", " ")}
        </span>
      </header>
      {error && <p role="alert">{error}</p>}
      {run?.error && <p role="alert">{run.error}</p>}
      {run?.diagnostics && (
        <details>
          <summary>Run diagnostics</summary>
          {run.diagnostics.stages.length > 0 ? (
            <>
              <p>{run.diagnostics.usage.searches} search attempts · {run.diagnostics.usage.retry_count} search retries · {run.diagnostics.usage.model_calls} model calls</p>
              <p>Input tokens {run.diagnostics.usage.input_tokens ?? "unreported"} · Output tokens {run.diagnostics.usage.output_tokens ?? "unreported"}</p>
              <ol>{run.diagnostics.stages.map((entry, index) => (
                <li key={index}>{entry.stage} · {entry.seconds.toFixed(3)} s</li>
              ))}</ol>
            </>
          ) : <p>No stage measurements recorded.</p>}
          <p>Guardrail detections</p>
          {Object.keys(run.diagnostics.guardrails).length ? <ul>{Object.entries(run.diagnostics.guardrails).map(([label, count]) => (
            <li key={label}>{label} · {count}</li>
          ))}</ul> : <p>None recorded.</p>}
        </details>
      )}
      {run?.decision && <p>Review {run.decision.action} · {run.decision.created} UTC</p>}
      {!review && !!run?.plan?.length && (
        <details>
          <summary>Research plan</summary>
          <ol>{run.plan.map(angle => <li key={angle}>{angle}</li>)}</ol>
        </details>
      )}
      {review && (
        <>
          <label>
            Research angles · one per line
            <textarea
              rows={4}
              value={angles}
              onChange={(e) => setAngles(e.target.value)}
            />
          </label>
          <label>
            Review sources
            <select value={sourceMode} onChange={e => setSourceMode(e.target.value as Mode)}>
              <option value="files">Files only</option>
              <option value="hybrid">Files + web</option>
              <option value="web">Web only</option>
            </select>
          </label>
          {sourceMode !== "web" && (
            <ScopeSelector
              project={project}
              scope={scope}
              onChange={setScope}
            />
          )}
          <button
            className={styles.primary}
            disabled={busy || !angles.trim()}
            onClick={() => act("review")}
          >
            Approve plan and research
          </button>
        </>
      )}
      {run?.events?.length ? (
        <ol className={styles.timeline}>
          {run.events.map(event => (
            <li key={event.seq}>
              {event.stage}{" "}
              <small>{event.created} UTC </small>
              {typeof event.elapsed === "number" && (
                <small>{Math.round(event.elapsed)}s</small>
              )}
            </li>
          ))}
        </ol>
      ) : null}
      {run?.status === "completed" && !completed && (
        <a
          href={"#report-" + id}
          onClick={async (e) => {
            e.preventDefault();
            try {
              setCompleted(await api<NotebookReport>(base + "/reports/" + id));
            } catch (e) {
              setError(errorText(e));
            }
          }}
        >
          Read completed report
        </a>
      )}
      {completed && (
        <AgentHUD
          key={completed.id}
          report={completed}
          documents={project.documents}
        />
      )}
      {run && !terminal && (
        <button disabled={busy} onClick={() => act("cancel")}>
          Cancel run
        </button>
      )}
    </section>
  );
}

export default function Workspace({
  history,
  initialQuery = "",
}: {
  history: NotebookReport[];
  initialQuery?: string;
}) {
  const [projects, setProjects] = useState<Named[]>([]);
  const [pid, setPid] = useState("");
  const [project, setProject] = useState<Project | null>(null);
  const [scope, setScope] = useState<Scope>(rootScope);
  const [mode, setMode] = useState<Mode>("files");
  const [depth, setDepth] = useState<ResearchDepth>("deep");
  const [cloud, setCloud] = useState(false);
  const [query, setQuery] = useState(initialQuery);
  const [filter, setFilter] = useState("");
  const [run, setRun] = useState("");
  const [report, setReport] = useState<NotebookReport | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState<{
    kind: Kind | "projects";
    item?: Item;
  } | null>(null);
  const [name, setName] = useState("");
  const [parent, setParent] = useState("");
  const [rail, setRail] = useState<HTMLElement | null>(null);
  useEffect(() => setRail(document.getElementById("project-navigation")), []);
  const base = root + "/" + pid;
  const activeProject = useRef(pid);
  activeProject.current = pid;
  const refresh = useCallback(async () => {
    if (!pid) return;
    const result = await api<Project>(base);
    if (activeProject.current === pid) setProject(result);
  }, [base, pid]);
  useEffect(() => {
    void api<Named[]>(root)
      .then((list) => {
        setProjects(list);
        const params = new URLSearchParams(location.search);
        const selected = list.find((p) => p.id === params.get("project"));
        setPid(selected?.id || list[0]?.id || "");
        if (selected) setRun(params.get("run") || "");
      })
      .catch((e) => setErr(errorText(e)));
  }, []);
  useEffect(() => {
    void refresh().catch((e) => setErr(errorText(e)));
  }, [refresh]);
  useEffect(() => {
    if (
      !project?.documents.some((d) =>
        ["parsing", "queued", "indexing"].includes(d.status || ""),
      )
    )
      return;
    const t = setTimeout(
      () => void refresh().catch((e) => setErr(errorText(e))),
      700,
    );
    return () => clearTimeout(t);
  }, [project, refresh]);
  function select(id: string, r = "") {
    setPid(id);
    setRun(r);
    setReport(null);
    setScope(rootScope);
    setProject(null);
    window.history.replaceState(
      null,
      "",
      id ? "?project=" + id + (r ? "&run=" + r : "") : "/",
    );
  }
  async function action(fn: () => Promise<void>) {
    setBusy(true);
    setErr("");
    try {
      await fn();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  function editor(kind: Kind | "projects", item?: Item) {
    setEdit({ kind, item });
    setName(item ? itemName(item) : "");
    setParent((item ? item.folder_id : scope.folder_id) || "");
  }
  async function saveEdit() {
    if (!edit) return;
    const path = edit.kind === "projects" ? root : base + "/" + edit.kind;
    const saved = await api<Named>(
      path + (edit.item ? "/" + edit.item.id : ""),
      edit.item ? "PATCH" : "POST",
      { name, folder_id: parent || null },
    );
    if (edit.kind === "projects") {
      setProjects(await api(root));
      if (!edit.item) select(saved.id);
    }
    await refresh();
    setEdit(null);
  }
  async function remove() {
    if (!edit?.item || !confirm("Delete " + itemName(edit.item) + "?")) return;
    await api(
      (edit.kind === "projects" ? root : base + "/" + edit.kind) +
        "/" +
        edit.item.id,
      "DELETE",
    );
    if (edit.kind === "projects") {
      const list = await api<Named[]>(root);
      setProjects(list);
      select(list[0]?.id || "");
    } else {
      setScope(rootScope);
      await refresh();
    }
    setEdit(null);
  }
  async function upload(files: File[], attach: boolean, preserveFolders = false) {
    if (files.length > 60) {
      throw new Error("Select at most 60 files at a time.");
    }
    const added: string[] = [];
    const folders = [...(project?.folders ?? [])];
    const folderIds = new Map(
      folders.map((item) => [`${item.folder_id || ""}/${item.name}`, item.id]),
    );
    try {
      for (const file of files) {
        let folderId = scope.folder_id;
        const relative = preserveFolders
          ? file.webkitRelativePath.split("/").filter(Boolean)
          : [];
        for (const segment of relative.slice(1, -1)) {
          if (segment.length > 160) {
            throw new Error("A folder name exceeds the 160-character limit.");
          }
          const key = `${folderId || ""}/${segment}`;
          let childId = folderIds.get(key);
          if (!childId) {
            const child = await api<Item>(base + "/folders", "POST", {
              name: segment,
              folder_id: folderId,
            });
            childId = child.id;
            folderIds.set(key, childId);
            folders.push(child);
          }
          folderId = childId;
        }
        const form = new FormData();
        form.append("file", file);
        if (folderId) form.append("folder_id", folderId);
        const result = await api<{ id: string }>(
          base + "/documents",
          "POST",
          form,
        );
        added.push(result.id);
      }
    } finally {
      if (activeProject.current === pid && attach && added.length) {
        setScope((current) =>
          current.folder_id === scope.folder_id
            ? {
                ...current,
                include_subfolders:
                  current.include_subfolders || preserveFolders,
                document_ids: Array.from(
                  new Set([...current.document_ids, ...added]),
                ),
              }
            : current,
        );
        if (mode === "web") setMode("hybrid");
      }
      await refresh();
    }
  }
  const drop = (attach: boolean) => (event: React.DragEvent) => {
    event.preventDefault();
    const files = Array.from(event.dataTransfer.files);
    if (!busy && files.length) void action(() => upload(files, attach));
  };
  const picker = (label: string, attach: boolean) => (
    <label className={styles.upload}>
      <Upload size={16} />
      {attach ? "Attach files" : "Upload files"}
      <input
        aria-label={label}
        type="file"
        accept=".pdf,.md,.txt"
        multiple
        disabled={busy}
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (files.length) void action(() => upload(files, attach));
        }}
      />
    </label>
  );
  const folderPicker = (label: string, attach: boolean) => (
    <label className={styles.upload}>
      <FolderPlus size={16} />
      {attach ? "Attach folder" : "Upload folder"}
      <input
        aria-label={label}
        type="file"
        accept=".pdf,.md,.txt"
        multiple
        disabled={busy}
        ref={(element) => element?.setAttribute("webkitdirectory", "")}
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (files.length) void action(() => upload(files, attach, true));
        }}
      />
    </label>
  );
  return (
    <div className={styles.workspace}>
      <header>
        <small>Research workspace</small>
        <h1>Projects</h1>
      </header>
      {rail &&
        createPortal(
          <nav className={styles.rail} aria-label="Project folders">
            <label>
              Current project
              <select value={pid} onChange={(e) => select(e.target.value)}>
                <option value="">Choose project</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            {project && (
              <>
                <label>
                  Browse folder
                  <select
                    value={scope.folder_id || ""}
                    onChange={(e) =>
                      setScope({
                        ...rootScope,
                        folder_id: e.target.value || null,
                      })
                    }
                  >
                    <option value="">Project root</option>
                    {project.folders.map((f) => (
                      <option key={f.id} value={f.id}>
                        {ancestors(project.folders, f.id)
                          .map(itemName)
                          .join(" / ")}
                      </option>
                    ))}
                  </select>
                </label>
                <button onClick={() => editor("folders")}>
                  <FolderPlus size={14} /> New folder
                </button>
              </>
            )}
          </nav>,
          rail,
        )}
      {err && <p role="alert">{err}</p>}
      <div className={styles.bar}>
        <select
          aria-label="Current project"
          value={pid}
          onChange={(e) => select(e.target.value)}
        >
          <option value="">Select a project</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <button onClick={() => editor("projects")}>
          <Plus size={16} /> New project
        </button>
        {project && (
          <button onClick={() => editor("projects", project)}>
            Edit project
          </button>
        )}
      </div>
      {project && pid === project.id && (
        <>
          <section
            className={styles.panel}
            onDragOver={(e) => e.preventDefault()}
            onDrop={drop(true)}
          >
            <header>
              <h2>Research in {project.name}</h2>
              {picker("Attach files to research", true)}
              {folderPicker("Attach a folder to research", true)}
            </header>
            <textarea
              aria-label="Project research question"
              placeholder="Ask a question about your sources…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              maxLength={4000}
            />
            <div className={styles.bar}>
              <label>
                Sources
                <select
                  value={mode}
                  onChange={(e) => setMode(e.target.value as Mode)}
                >
                  <option value="files">Files only</option>
                  <option value="hybrid">Files + web</option>
                  <option value="web">Web only</option>
                </select>
              </label>
              <label>
                Depth
                <select
                  value={depth}
                  onChange={(e) => setDepth(e.target.value as ResearchDepth)}
                >
                  <option value="deep">Deep · review plan</option>
                  <option value="quick">Quick</option>
                </select>
              </label>
            </div>
            {mode !== "web" && (
              <>
                <ScopeSelector
                  project={project}
                  scope={scope}
                  onChange={setScope}
                />
                <label className={styles.check}>
                  <input
                    type="checkbox"
                    checked={cloud}
                    onChange={(e) => setCloud(e.target.checked)}
                  />{" "}
                  Allow sanitized passages in cloud generation
                </label>
                <p>
                  Embeddings run locally.{" "}
                  {cloud
                    ? "The configured cloud model may receive selected redacted passages."
                    : "Document findings use the configured local provider."}
                </p>
              </>
            )}
            <button
              className={styles.primary}
              disabled={
                busy ||
                !query.trim() ||
                (mode !== "web" &&
                  scope.document_ids.some(
                    (id) =>
                      project.documents.find((d) => d.id === id)?.status !==
                      "ready",
                  ))
              }
              onClick={() =>
                action(async () => {
                  const r = await api<Run>(base + "/runs", "POST", {
                    query,
                    depth,
                    mode,
                    ...scope,
                    document_ids: mode === "web" ? [] : scope.document_ids,
                    cloud_documents: mode !== "web" && cloud,
                  });
                  setRun(r.id);
                  setReport(null);
                  window.history.replaceState(
                    null,
                    "",
                    "?project=" + pid + "&run=" + r.id,
                  );
                  await refresh();
                })
              }
            >
              Start research
            </button>
          </section>
          {run && (
            <RunView
              key={"run-" + run}
              base={base}
              id={run}
              project={project}
              refresh={refresh}
            />
          )}
          <section
            className={styles.panel}
            onDragOver={(e) => e.preventDefault()}
            onDrop={drop(false)}
          >
            <header>
              <h2>Project library</h2>
              {picker("Upload to library", false)}
              {folderPicker("Upload a folder to the library", false)}
            </header>
            <div className={styles.bar}>
              <input
                placeholder="Find files and reports"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
              <button onClick={() => editor("folders")}>
                <FolderPlus size={16} /> New folder
              </button>
            </div>
            {(["folders", "documents", "reports"] as const).map((kind) => (
              <div key={kind}>
                <h3>{kind}</h3>
                {project[kind]
                  .filter((i) =>
                    itemName(i).toLowerCase().includes(filter.toLowerCase()),
                  )
                  .map((i) => (
                    <div className={styles.row} key={i.id}>
                      <button
                        onClick={() =>
                          kind === "reports"
                            ? action(async () =>
                                setReport(
                                  await api<NotebookReport>(
                                    base + "/reports/" + i.id,
                                  ),
                                ),
                              )
                            : kind === "folders"
                              ? setScope({ ...rootScope, folder_id: i.id })
                              : editor(kind, i)
                        }
                      >
                        {kind === "folders" ? (
                          <Folder size={15} />
                        ) : (
                          <FileText size={15} />
                        )}{" "}
                        {itemName(i)}
                      </button>
                      <small>
                        {ancestors(project.folders, i.folder_id)
                          .map(itemName)
                          .join(" / ") || "Project root"}{" "}
                        {i.status} {i.error}
                      </small>
                      <button
                        aria-label={"Edit " + itemName(i)}
                        onClick={() => editor(kind, i)}
                      >
                        <Pencil size={14} />
                      </button>
                    </div>
                  ))}
              </div>
            ))}
            {!!history.length && (
              <button
                onClick={() =>
                  action(async () => {
                    await api(base + "/import", "POST", { reports: history });
                    await refresh();
                  })
                }
              >
                Import browser reports
              </button>
            )}
          </section>
          {report && (
            <AgentHUD
              key={"report-" + report.id}
              report={report}
              documents={project.documents}
            />
          )}
          <section className={styles.panel}>
            <h2>Run history</h2>
            {project.runs.map((r) => (
              <div className={styles.row} key={r.id}>
                <button
                  onClick={() => {
                    setRun(r.id);
                    window.history.replaceState(
                      null,
                      "",
                      "?project=" + pid + "&run=" + r.id,
                    );
                  }}
                >
                  {r.query}
                </button>
                <small>
                  {r.status} ·{" "}
                  {project.folders.find((f) => f.id === r.folder_id)?.name ||
                    "Project root"}
                </small>
              </div>
            ))}
          </section>
        </>
      )}
      {edit && (
        <Modal
          title={
            (edit.item ? "Edit " : "New ") +
            {
              projects: "project",
              folders: "folder",
              documents: "document",
              reports: "report",
            }[edit.kind]
          }
          close={() => setEdit(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void action(saveEdit);
            }}
          >
            <label>
              Name
              <input
                autoFocus
                required
                maxLength={160}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            {edit.kind !== "projects" && (
              <label>
                Parent folder
                <select
                  value={parent}
                  onChange={(e) => setParent(e.target.value)}
                >
                  <option value="">Project root</option>
                  {project?.folders
                    .filter(
                      (f) =>
                        edit.kind !== "folders" ||
                        !ancestors(project.folders, f.id).some(
                          (a) => a.id === edit.item?.id,
                        ),
                    )
                    .map((f) => (
                      <option key={f.id} value={f.id}>
                        {ancestors(project.folders, f.id)
                          .map(itemName)
                          .join(" / ")}
                      </option>
                    ))}
                </select>
              </label>
            )}
            <div className={styles.bar}>
              <button disabled={busy} className={styles.primary}>
                Save
              </button>
              {edit.item && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => action(remove)}
                >
                  Delete
                </button>
              )}
            </div>
            {err && <p role="alert">{err}</p>}
          </form>
        </Modal>
      )}
    </div>
  );
}
