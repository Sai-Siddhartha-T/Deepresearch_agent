"use client";

import { useEffect, useRef, useState } from "react";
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
  History,
  Layers3,
  Library,
  Menu,
  Orbit,
  Plus,
  Search,
  Settings2,
  SlidersHorizontal,
  Square,
  Telescope,
  Waypoints,
  X,
} from "lucide-react";
import Workspace from "./Workspace";
import Terrain from "./Terrain";
import { AgentHUD } from "./AgentHUD";
import type {
  NotebookReport,
  ResearchApiEvent,
  ResearchDepth,
  ResearchModelPreference,
} from "@/types/research";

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
  const [profile, setProfile] = useState(defaults);
  const [draft, setDraft] = useState(defaults);
  const [history, setHistory] = useState<NotebookReport[]>([]);
  const [page, setPage] = useState<
    "studio" | "library" | "report" | "projects"
  >("studio");
  const [report, setReport] = useState<NotebookReport | null>(null);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [depth, setDepth] = useState(defaults.depth);
  const [running, setRunning] = useState(false);
  const [trace, setTrace] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const [mobileNav, setMobileNav] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const controller = useRef<AbortController | null>(null);
  const historyReady = useRef(false);
  const recentHistory = useRef<NotebookReport[]>([]);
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
    return () => { migration.abort(); controller.current?.abort(); };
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
      setTrace([]);
      setNotice("");
    }
    requestAnimationFrame(() => input.current?.focus());
  }
  function showLibrary() {
    setPage("library");
    setMobileNav(false);
    setSearch("");
  }
  function stop() {
    controller.current?.abort();
    controller.current = null;
    setRunning(false);
    setNotice("Research stopped. Your question is ready to edit.");
  }
  async function run() {
    const question = query.trim();
    if (!question || controller.current) return;
    const session = new AbortController();
    controller.current = session;
    setRunning(true);
    setNotice("");
    setTrace(["Starting research…"]);
    try {
      const response = await fetch("/api/research", {
        method: "POST",
        body: JSON.stringify({
          query: question,
          depth,
          model_preference: profile.model,
        }),
        headers: { "Content-Type": "application/json" },
        signal: session.signal,
      });
      if (!response.ok || !response.body)
        throw new Error(
          response.status === 503
            ? "The research API is offline. Start the Python API and retry."
            : "Research could not start (HTTP " + response.status + ").",
        );
      const reader = response.body.getReader(),
        decoder = new TextDecoder();
      let buffer = "",
        finished = false;
      function event(block: string) {
        const line = block.split(/\r?\n/).find((l) => l.startsWith("data:"));
        if (!line || session.signal.aborted) return;
        const item: ResearchApiEvent = JSON.parse(line.slice(5));
        if (item.type === "error")
          throw new Error(item.message || "Research failed.");
        if (item.type === "progress" && item.message) {
          const message = item.message;
          setTrace((prev) => [...prev, message]);
        }
        if (item.type === "report" && item.markdown) {
          const entry = {
            id: crypto.randomUUID(),
            created: new Date().toISOString(),
            title: item.report?.query || "Research report",
            query: item.report?.query || "",
            markdown: item.markdown,
            sources: item.report?.sources || [],
            stats: item.report?.stats,
          };
          const recent = [entry, ...recentHistory.current].slice(0, 24);
          recentHistory.current = recent;
          setHistory(recent);
          openReport(entry);
          finished = true;
          try {
            localStorage.setItem(historyReady.current ? "fieldnote.library" : "fieldnote.library.pending", JSON.stringify(recent));
          } catch {
            setNotice(
              "Report available for this visit. Download a copy to keep it.",
            );
          }
        }
      }
      while (!session.signal.aborted) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const blocks = buffer.split(/\r?\n\r?\n/);
        buffer = blocks.pop() || "";
        blocks.forEach(event);
        if (done) {
          if (buffer.trim()) event(buffer);
          break;
        }
      }
      if (!finished && !session.signal.aborted)
        throw new Error(
          "The stream ended before a report arrived. Retry your question.",
        );
    } catch (err) {
      if (!session.signal.aborted)
        setNotice(err instanceof Error ? err.message : "Research failed.");
    } finally {
      if (controller.current === session) {
        controller.current = null;
        setRunning(false);
      }
    }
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
      {mobileNav && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => setMobileNav(false)}
        />
      )}
      <aside className={"rail " + (mobileNav ? "open" : "")}>
        <a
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
          Fieldnote
        </a>
        <button className="new-button" onClick={studio}>
          <Plus size={18} />
          {running ? "Active research" : "New research"}
        </button>
        <div className="nav-label">Workspace</div>
        <button
          className={"nav-item " + (page === "studio" ? "current" : "")}
          onClick={() => {
            setPage("studio");
            setMobileNav(false);
          }}
        >
          <Compass />
          Research studio
        </button>
        <button
          className={"nav-item " + (page === "library" ? "current" : "")}
          onClick={showLibrary}
        >
          <Library />
          Report library<span className="count">{library.length}</span>
        </button>
        <button
          className={"nav-item " + (page === "projects" ? "current" : "")}
          onClick={() => {
            setPage("projects");
            setMobileNav(false);
          }}
        >
          <Layers3 />
          Projects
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
          <button className="profile" onClick={settings}>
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
      </aside>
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
          {page === "projects" && <Workspace history={history} />}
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
                <Terrain motionEnabled={profile.motion} />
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
                  onChange={(e) => setQuery(e.target.value)}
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
                <div className="composer-tools">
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
                  <span className="web-mode">
                    <Orbit size={15} /> Web sources
                  </span>
                  {running ? (
                    <button type="button" className="launch" onClick={stop}>
                      <Square size={14} /> Stop
                    </button>
                  ) : (
                    <button
                      type="submit"
                      className="launch"
                      disabled={!query.trim()}
                    >
                      <ArrowUp size={16} /> Research
                    </button>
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
            <span>Interactive terrain</span>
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
