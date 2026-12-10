"use client";

import { useEffect, useRef, useState } from "react";
import { motion as Motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  ArrowUp,
  AudioWaveform,
  BookOpen,
  ChartNoAxesCombined,
  ChevronDown,
  ChevronRight,
  Compass,
  FileText,
  Fingerprint,
  FlaskConical,
  FolderPlus,
  History,
  Layers3,
  Library,
  Menu,
  Orbit,
  Paperclip,
  Plus,
  Search,
  Settings2,
  SlidersHorizontal,
  Square,
  Telescope,
  Waypoints,
  X,
} from "lucide-react";
import { useAttachments, type SourceMode } from "./useAttachments";
import { useResearchRun } from "./useResearchRun";
import Workspace from "./Workspace";
import Sidebar from "./Sidebar";
import dynamic from "next/dynamic";
import { FloatingWidgets } from "./observatory/FloatingWidgets";
import { AgentHUD } from "./AgentHUD";
import type {
  NotebookReport,
  ResearchDepth,
  ResearchModelPreference,
} from "@/types/research";

const CosmicCanvas = dynamic(
  () => import("./observatory/CosmicCanvas").then((module) => module.CosmicCanvas),
  { ssr: false },
);

const defaults = {
  name: "Researcher",
  depth: "deep" as ResearchDepth,
  model: "primary" as ResearchModelPreference,
  motion: true,
};
type Profile = typeof defaults;
const prompts = [
  {
    title: "Market intelligence",
    question: "How is AI reshaping the semiconductor market?",
    icon: ChartNoAxesCombined,
    color: "purple",
  },
  {
    title: "Science & technology",
    question: "How close are solid-state batteries to mass production?",
    icon: FlaskConical,
    color: "mint",
  },
  {
    title: "Policy & society",
    question: "How is the EU AI Act changing model development?",
    icon: Waypoints,
    color: "amber",
  },
];

function load<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) || "null") ?? fallback;
  } catch {
    return fallback;
  }
}

export function ResearchApp({ samples }: { samples: NotebookReport[] }) {
  const prefersReducedMotion = useReducedMotion();
  const [profile, setProfile] = useState(defaults);
  const [draft, setDraft] = useState(defaults);
  const [history, setHistory] = useState<NotebookReport[]>([]);
  const [page, setPage] = useState<
    "studio" | "library" | "report" | "projects"
  >("studio");
  const [report, setReport] = useState<NotebookReport | null>(null);
  const [stroke,setStroke] = useState(0);
  const [typing,setTyping] = useState(false);
  useEffect(()=>{
    if (!stroke) return;
    setTyping(true);
    const timer=setTimeout(()=>setTyping(false),750);
    return ()=>clearTimeout(timer);
  },[stroke]);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [depth, setDepth] = useState(defaults.depth);
  const [notice, setNotice] = useState("");
  const [mobileNav, setMobileNav] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const historyReady = useRef(false);
  const recentHistory = useRef<NotebookReport[]>([]);
  const { sourceMode, setSourceMode, sourceProjectId, sourceProjectName, attachments,
    uploadingSources, attachSourceFiles, removeAttachment, retryUpload } = useAttachments(query, setNotice);
  const { running, trace, clearTrace, run, stop } = useResearchRun({
    query, depth, model: profile.model, sourceMode, sourceProjectId, attachments, setNotice,
    onReport: rememberReport,
    onProjectRun(project, runId) {
      setPage("projects");
      window.history.replaceState(null, "", `?project=${encodeURIComponent(project)}&run=${encodeURIComponent(runId)}`);
    },
  });
  function rememberReport(entry: NotebookReport) {
    const recent = [entry, ...recentHistory.current].slice(0, 24);
    recentHistory.current = recent;
    setHistory(recent);
    openReport(entry);
    try {
      localStorage.setItem(historyReady.current ? "fieldnote.library" : "fieldnote.library.pending", JSON.stringify(recent));
    } catch {
      setNotice(
        "Report available for this visit. Download a copy to keep it.",
      );
    }
  }
  const observatoryStatus = running ? "researching" : typing ? "typing" : "idle";
  const library = [...history, ...samples];

  useEffect(() => {
    if (new URLSearchParams(location.search).has("project"))
      setPage("projects");
    const p = { ...defaults, ...load<Profile>("fieldnote.profile", defaults) };
    setProfile(p);
    setDepth(p.depth);
    const prior = load<NotebookReport[]>("fieldnote.library", []);
    const pending = load<NotebookReport[]>("fieldnote.library.pending", []);
    const saved = [...(Array.isArray(pending) ? pending : []), ...(Array.isArray(prior) ? prior : [])];
    const migration = new AbortController();
    if (Array.isArray(saved) && saved.length) {
      const reports = saved.filter(r => r?.id && typeof r.markdown === "string" && Array.isArray(r.sources)).slice(0, 24);
      void fetch("/api/workspace/history/sanitize", {
        method: "POST", signal: migration.signal, headers: {"Content-Type": "application/json"},
        body: JSON.stringify({reports}),
      }).then(async res => {
        if (!res.ok) throw new Error();
        const safe: NotebookReport[] = await res.json();
        if (!migration.signal.aborted) {
          const combined = [...recentHistory.current, ...safe].filter((r, i, list) => list.findIndex(v => v.id === r.id) === i).slice(0, 24);
          recentHistory.current = combined;
          setHistory(combined);
          historyReady.current = true;
          localStorage.setItem("fieldnote.library", JSON.stringify(combined));
          localStorage.removeItem("fieldnote.library.pending");
        }
      }).catch(() => {
        if (!migration.signal.aborted) setNotice("Browser history needs the local privacy service. Restart Fieldnote and reload.");
      });
    } else historyReady.current = true;
    return () => { migration.abort(); };
  }, []);

  function settings() {
    setDraft(profile);
    setMobileNav(false);
    dialog.current?.showModal();
  }
  function saveProfile() {
    const p = { ...draft, name: draft.name.trim() || defaults.name };
    setProfile(p);
    setDepth(p.depth);
    dialog.current?.close();
    try {
      localStorage.setItem("fieldnote.profile", JSON.stringify(p));
    } catch {
      setNotice(
        "Settings apply for this visit. Browser storage is unavailable.",
      );
    }
  }
  function openReport(item: NotebookReport) {
    setReport(item);
    setPage("report");
    setMobileNav(false);
    window.scrollTo(0, 0);
  }
  function studio() {
    setPage("studio");
    setMobileNav(false);
    if (!running) {
      setQuery("");
      clearTrace();
      setNotice("");
    }
    requestAnimationFrame(() => input.current?.focus());
  }
  function showLibrary() {
    setPage("library");
    setMobileNav(false);
    setSearch("");
  }
  function reportRow(item: NotebookReport) {
    return (
      <button
        key={item.id}
        className="report-row"
        onClick={() => openReport(item)}
      >
        <span className="file-icon">
          <FileText size={18} />
        </span>
        <span className="row-title">
          {item.title}
          <small>
            {item.sample ? "Example report" : "Research report"} ·{" "}
            {item.sources.length} sources
          </small>
        </span>
        <ChevronRight size={16} />
      </button>
    );
  }
  return (
    <div className="workspace">
      <CosmicCanvas key={page === "studio" ? "studio" : "workspace"} motion={profile.motion && prefersReducedMotion === false} status={observatoryStatus} stroke={stroke} />
      {mobileNav && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => setMobileNav(false)}
        />
      )}
      <Sidebar mobileOpen={mobileNav}>
        <a
          aria-label="Fieldnote home" title="Fieldnote home"
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            studio();
          }}
        >
          <span className="brandmark">
            <AudioWaveform size={22} />
          </span>
          <span className="rail-label">Fieldnote</span>
        </a>
        <button aria-label={running ? "Active research" : "New research"} title={running ? "Active research" : "New research"} className="new-button" onClick={studio}>
          <Plus size={18} />
          <span className="rail-label">{running ? "Active research" : "New research"}</span>
        </button>
        <div className="nav-label">Workspace</div>
        <button
          aria-label="Research studio" title="Research studio"
          aria-current={page === "studio" ? "page" : undefined}
          className={"nav-item " + (page === "studio" ? "current" : "")}
          onClick={() => {
            setPage("studio");
            setMobileNav(false);
          }}
        >
          <Compass />
          <span className="rail-label">Research studio</span>
        </button>
        <button
          aria-label="Report library" title="Report library"
          aria-current={page === "library" ? "page" : undefined}
          className={"nav-item " + (page === "library" ? "current" : "")}
          onClick={showLibrary}
        >
          <Library />
          <span className="rail-label">Report library</span><span className="count">{library.length}</span>
        </button>
        <button
          aria-label="Projects" title="Projects"
          aria-current={page === "projects" ? "page" : undefined}
          className={"nav-item " + (page === "projects" ? "current" : "")}
          onClick={() => {
            setPage("projects");
            setMobileNav(false);
          }}
        >
          <Layers3 />
          <span className="rail-label">Projects</span>
        </button>
        {page === "projects" && <div id="project-navigation" />}
        <div className="nav-label recent-label">Recent research</div>
        {history.length ? (
          history.slice(0, 5).map((item) => (
            <button
              key={item.id}
              className="recent"
              onClick={() => openReport(item)}
            >
              <History size={14} />
              <span>{item.title}</span>
            </button>
          ))
        ) : (
          <p className="no-recent">Your completed runs appear here.</p>
        )}
        <div className="rail-bottom">
          <button aria-label="Profile settings" title="Profile settings" className="profile" onClick={settings}>
            <span className="avatar">
              {profile.name.slice(0, 1).toUpperCase()}
            </span>
            <span>
              {profile.name}
              <small>Local profile</small>
            </span>
            <Settings2 size={17} />
          </button>
        </div>
      </Sidebar>
      <main className="main">
        <header className="topbar">
          <button
            className="mobile-toggle icon"
            aria-label="Open navigation"
            onClick={() => setMobileNav(true)}
          >
            <Menu />
          </button>
          <span className="breadcrumb">Workspace</span>
          <span className="slash">/</span>
          <strong>
            {page === "studio"
              ? "Research studio"
              : page === "library"
                ? "Report library"
                : page === "projects"
                  ? "Projects"
                  : "Report"}
          </strong>
          <button className="top-settings" onClick={settings}>
            <SlidersHorizontal size={15} /> Settings
          </button>
        </header>
        <div className="content">
          {page === "projects" && (
            <Workspace history={history} initialQuery={query} />
          )}
          {notice && (
            <div className="notice" role="status">
              {notice}
              <button
                className="icon"
                aria-label="Dismiss message"
                onClick={() => setNotice("")}
              >
                <X size={15} />
              </button>
            </div>
          )}
          {page === "studio" && (
            <>
              <section className="hero">
                <FloatingWidgets
                  motion={profile.motion && !prefersReducedMotion}
                  status={observatoryStatus}
                />
                <div className="hero-copy">
                  <div className="eyebrow">
                    <span className="line" /> Research studio
                  </div>
                  <h1>
                    Explore the
                    <br />
                    <i>unknown.</i>
                  </h1>
                  <p>
                    Investigate a question. Trace the evidence.
                    <br />
                    Build a report you can stand behind.
                  </p>
                </div>
              </section>
              <form
                className="composer"
                onPointerMove={(event) => {
                  if (event.pointerType === "touch") return;
                  const rect = event.currentTarget.getBoundingClientRect();
                  event.currentTarget.style.setProperty(
                    "--glow-x",
                    `${event.clientX - rect.left}px`,
                  );
                  event.currentTarget.style.setProperty(
                    "--glow-y",
                    `${event.clientY - rect.top}px`,
                  );
                }}
                onDragOver={(event) => {
                  if (event.dataTransfer.types.includes("Files"))
                    event.preventDefault();
                }}
                onDrop={(event) => {
                  const files = Array.from(event.dataTransfer.files);
                  if (files.length) {
                    event.preventDefault();
                    void attachSourceFiles(files);
                  }
                }}
                onSubmit={(e) => {
                  e.preventDefault();
                  void run();
                }}
              >
                <label className="sr-only" htmlFor="question">
                  Research question
                </label>
                <textarea
                  ref={input}
                  id="question"
                  rows={2}
                  maxLength={4000}
                  disabled={running}
                  value={query}
                  onChange={(e) => { setQuery(e.target.value); setStroke(n => n + 1); }}
                  placeholder="What would you like to research?"
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      void run();
                    }
                  }}
                />
                <div className="source-attachments">
                  <span className="source-limits">
                    PDF, Markdown, or UTF-8 TXT · up to 60 files
                  </span>
                  {uploadingSources && (
                    <span role="status" className="source-limits">
                      Uploading and indexing…
                    </span>
                  )}
                </div>
                {attachments.length > 0 && (
                  <div className="attached-sources" aria-live="polite">
                    {sourceProjectName && (
                      <p>Saved in project: {sourceProjectName}</p>
                    )}
                    {sourceMode === "web" && (
                      <p>Switch to Files only or Files + web to use these sources.</p>
                    )}
                    {attachments.map((item) => (
                      <div className="attached-source" key={item.id}>
                        <span className="attached-source-name">{item.name}</span>
                        <span className={"source-status " + item.status}>
                          {item.status}
                          {item.error ? ` · ${item.error}` : ""}
                        </span>
                        <button
                          type="button"
                          className="icon"
                          aria-label={`Remove ${item.name} from this research selection`}
                          disabled={running || uploadingSources}
                          onClick={() =>
                            removeAttachment(item.id)
                          }
                        >
                          <X size={14} />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
                {retryUpload && <button type="button" className="source-picker" disabled={running || uploadingSources} onClick={retryUpload}>Retry failed upload</button>}
                <div className="composer-tools">
                  <label className="source-picker">
                    <Paperclip size={15} />
                    Attach files
                    <input
                      type="file"
                      aria-label="Choose source files from your computer"
                      accept=".pdf,.md,.txt"
                      multiple
                      disabled={running || uploadingSources}
                      onChange={(event) => {
                        const files = Array.from(event.target.files ?? []);
                        event.target.value = "";
                        void attachSourceFiles(files);
                      }}
                    />
                  </label>
                  <label className="source-picker">
                    <FolderPlus size={15} />
                    Attach folder
                    <input
                      type="file"
                      aria-label="Choose a source folder from your computer"
                      accept=".pdf,.md,.txt"
                      multiple
                      disabled={running || uploadingSources}
                      ref={(element) =>
                        element?.setAttribute("webkitdirectory", "")
                      }
                      onChange={(event) => {
                        const files = Array.from(event.target.files ?? []);
                        event.target.value = "";
                        void attachSourceFiles(files, true);
                      }}
                    />
                  </label>
                  <div className="mode">
                    <Layers3 size={15} />
                    <select
                      aria-label="Research depth"
                      disabled={running}
                      value={depth}
                      onChange={(e) =>
                        setDepth(e.target.value as ResearchDepth)
                      }
                    >
                      <option value="deep">Deep research</option>
                      <option value="quick">Quick scan</option>
                    </select>
                    <ChevronDown size={13} />
                  </div>
                  <label className="mode source-mode">
                    <Orbit size={15} />
                    <select
                      aria-label="Research source mode"
                      disabled={running}
                      value={sourceMode}
                      onChange={(event) =>
                        setSourceMode(event.target.value as SourceMode)
                      }
                    >
                      <option value="web">Web only</option>
                      <option value="files">Files only</option>
                      <option value="hybrid">Files + web</option>
                    </select>
                    <ChevronDown size={13} />
                  </label>
                  {running ? (
                    <button type="button" className="launch" onClick={stop}>
                      <Square size={14} /> Stop
                    </button>
                  ) : (
                    <Motion.button
                      type="submit"
                      className="launch"
                      disabled={
                        !query.trim() ||
                        uploadingSources ||
                        (sourceMode !== "web" &&
                          (!attachments.length ||
                            attachments.some((item) => item.status !== "ready")))
                      }
                      whileHover={
                        profile.motion && !prefersReducedMotion
                          ? { y: -2, scale: 1.035 }
                          : undefined
                      }
                      whileTap={
                        profile.motion && !prefersReducedMotion
                          ? { y: 1, scale: 0.96 }
                          : undefined
                      }
                      transition={{
                        type: "spring",
                        stiffness: 440,
                        damping: 20,
                      }}
                    >
                      <ArrowUp size={16} /> Research
                      <kbd aria-hidden="true">⌘↵</kbd>
                    </Motion.button>
                  )}
                </div>
              </form>
              {trace.length > 0 && (
                <details className="trace" open={running || undefined}>
                  <summary>
                    <Activity size={16} />
                    {running ? "Research in progress" : "Run activity"}
                  </summary>
                  <ol aria-live="polite">
                    {trace.map((t, i) => (
                      <li key={i}>{t}</li>
                    ))}
                  </ol>
                </details>
              )}
              <section className="directions">
                <div className="section-title">
                  <Telescope />
                  <h2>Research starters</h2>
                </div>
                <div className="cards">
                  {prompts.map(({ title, question, icon: Icon, color }) => (
                    <button
                      disabled={running}
                      key={title}
                      className={"starter " + color}
                      data-motion={profile.motion ? "on" : "off"}
                      onPointerMove={(event) => {
                        if (!profile.motion || event.pointerType === "touch")
                          return;
                        const rect = event.currentTarget.getBoundingClientRect();
                        const x = (event.clientX - rect.left) / rect.width;
                        const y = (event.clientY - rect.top) / rect.height;
                        event.currentTarget.style.setProperty(
                          "--tilt-x",
                          `${((0.5 - y) * 8).toFixed(2)}deg`,
                        );
                        event.currentTarget.style.setProperty(
                          "--tilt-y",
                          `${((x - 0.5) * 8).toFixed(2)}deg`,
                        );
                        event.currentTarget.style.setProperty(
                          "--glare-x",
                          `${(x * 100).toFixed(1)}%`,
                        );
                        event.currentTarget.style.setProperty(
                          "--glare-y",
                          `${(y * 100).toFixed(1)}%`,
                        );
                      }}
                      onPointerLeave={(event) => {
                        event.currentTarget.style.setProperty("--tilt-x", "0deg");
                        event.currentTarget.style.setProperty("--tilt-y", "0deg");
                      }}
                      onClick={() => {
                        setQuery(question);
                        input.current?.focus();
                      }}
                    >
                      <span className="topic-icon">
                        <Icon size={18} />
                      </span>
                      <small>{title}</small>
                      <strong>{question}</strong>
                    </button>
                  ))}
                </div>
              </section>
              <section className="library-preview">
                <div className="section-title">
                  <BookOpen />
                  <h2>
                    {history.length ? "Recent reports" : "Example reports"}
                  </h2>
                  <button onClick={showLibrary}>
                    View library <ChevronRight size={14} />
                  </button>
                </div>
                {library.slice(0, 3).map(reportRow)}
              </section>
            </>
          )}
          {page === "library" && (
            <section className="library-page">
              <span className="eyebrow">Workspace</span>
              <h1>Report library</h1>
              <label className="search-box">
                <Search size={18} />
                <input
                  placeholder="Search reports"
                  aria-label="Search reports"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              {library
                .filter((r) =>
                  (r.title + " " + r.query)
                    .toLowerCase()
                    .includes(search.toLowerCase()),
                )
                .map(reportRow)}
              {!library.some((r) =>
                (r.title + " " + r.query)
                  .toLowerCase()
                  .includes(search.toLowerCase()),
              ) && <p>No reports match your search.</p>}
            </section>
          )}
          {page === "report" && report && (
            <AgentHUD key={report.id} report={report} />
          )}
        </div>
      </main>
      <dialog
        className="settings"
        ref={dialog}
        aria-labelledby="settings-title"
        onClick={(e) => {
          if (e.target === e.currentTarget) dialog.current?.close();
        }}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveProfile();
          }}
        >
          <div className="setting-head">
            <span className="topic-icon purple">
              <Fingerprint size={20} />
            </span>
            <button
              className="icon"
              aria-label="Close settings"
              type="button"
              onClick={() => dialog.current?.close()}
            >
              <X size={18} />
            </button>
          </div>
          <h2 id="settings-title">Profile & settings</h2>
          <p>Preferences for this browser.</p>
          <label>
            Display name
            <input
              autoFocus
              maxLength={40}
              value={draft.name}
              onChange={(e) => setDraft({ ...draft, name: e.target.value })}
            />
          </label>
          <label>
            Default research depth
            <select
              value={draft.depth}
              onChange={(e) =>
                setDraft({ ...draft, depth: e.target.value as ResearchDepth })
              }
            >
              <option value="deep">Deep research</option>
              <option value="quick">Quick scan</option>
            </select>
          </label>
          <label>
            Preferred model
            <select
              value={draft.model}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  model: e.target.value as ResearchModelPreference,
                })
              }
            >
              <option value="primary">Primary model</option>
              <option value="fallback">Fallback model</option>
            </select>
          </label>
          <label className="motion-switch">
            <span>Cosmic motion</span>
            <input
              type="checkbox"
              checked={draft.motion}
              onChange={(e) => setDraft({ ...draft, motion: e.target.checked })}
            />
          </label>
          <button className="save">Save settings</button>
        </form>
      </dialog>
    </div>
  );
}
