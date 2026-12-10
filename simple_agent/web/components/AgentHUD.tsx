"use client";

import dynamic from "next/dynamic";
import { ClaimReviewDrawer, KnowledgeDelta } from "./ClaimReview";
import { Scene } from "./Scene";
import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  BookOpen,
  Download,
  ExternalLink,
  Network,
  ScanSearch,
} from "lucide-react";
import type { NotebookReport } from "@/types/research";

const EvidenceMap = dynamic(() => import("./EvidenceMap"), { ssr: false });

export function AgentHUD({
  report,
  documents,
}: {
  report: NotebookReport;
  documents?: { id: string }[];
}) {
  const [tab, setTab] = useState("Report");
  const [highlight, setHighlight] = useState<number | null>(null);
  function selectParagraph(line:number) {
    if(tab !== "Source Map") setTab("Report");
    setHighlight(line);
    requestAnimationFrame(() => document.getElementById(report.id+"-line-"+line)?.scrollIntoView({block:"center"}));
  }
  function anchor(line?:number) {
    return {id:report.id+"-line-"+line, className:line===highlight?"claim-highlight":undefined};
  }
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState<string | null>(null);
  const active = report.sources.find((s) => s.id === selected);
  const missing = Boolean(
    active?.document_id &&
    documents &&
    !documents.some((d) => d.id === active.document_id),
  );
  const [passage, setPassage] = useState("");
  useEffect(() => {
    setPassage("");
    if (
      missing ||
      !active?.document_id ||
      !active.url.startsWith("/api/workspace/projects/")
    )
      return;
    const ac = new AbortController();
    fetch(active.url, { signal: ac.signal, cache: "no-store" })
      .then(async (r) => {
        if (!r.ok) throw new Error();
        const p = await r.json();
        if (p.document_id !== active.document_id || p.chunk_id !== active.chunk_id ||
            p.version !== active.version || p.page !== active.page || p.section !== active.section) {
          throw new Error("Source location changed");
        }
        if (!ac.signal.aborted) setPassage(p.text);
      })
      .catch(() => {
        if (!ac.signal.aborted)
          setPassage("This source is unavailable or has been deleted.");
      });
    return () => ac.abort();
  }, [active, tab, missing]);
  const filtered = report.sources.filter(
    (s) =>
      filter === "all" ||
      (filter === "read" ? s.fetched : s.tier === "primary"),
  );

  function download() {
    const url = URL.createObjectURL(
      new Blob([report.markdown], { type: "text/markdown" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download =
      (report.title.replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 80) || "report") +
      ".md";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <section className="report-view">
      <span className="eyebrow">
        {report.sample ? "Example report" : "Research report"}
      </span>
      <h1>{report.title}</h1>
      <div className="metrics">
        <span>
          <b>{report.sources.length}</b> sources
        </span>
        <span>
          <b>{report.sources.filter((s) => s.fetched).length}</b> full texts
          read
        </span>
        {report.stats && (
          <span>
            <b>
              {report.stats.claims_verified}/{report.stats.claims}
            </b>{" "}
            findings with matching quotes
          </span>
        )}
      </div>
      {report.stats?.document_passages !== undefined && (
        <details className="trace">
          <summary>Evidence coverage and usage</summary>
          {report.stats.sources_supplied !== undefined && (
            <p>
              {report.stats.sources_cited} of {report.stats.sources_supplied} supplied web sources and document passages cited.
              {" "}{report.stats.documents_cited} distinct documents and {report.stats.web_sources_cited} web sources cited.
              {" "}{report.stats.open_gaps} open gaps.
            </p>
          )}
          <p>
            {report.stats.web_sources ?? 0} web sources ·{" "}
            {report.stats.document_passages} retrieved passages ·{" "}
            {report.stats.claims - report.stats.claims_verified} findings
            without a matching quote · {report.stats.conflict_flags ?? 0} flags
            to reconcile.
          </p>
          <p>
            {report.stats.searches} searches · {report.stats.model_calls ?? 0}{" "}
            model calls · {report.stats.retry_count ?? 0} search retries
            {report.stats.input_tokens != null &&
              " · " + report.stats.input_tokens + " input tokens"}
            {report.stats.output_tokens != null &&
              " · " + report.stats.output_tokens + " output tokens"}
            .
          </p>
        </details>
      )}
      <div className="tabstrip">
        {[
          [BookOpen, "Report"],
          [ScanSearch, "Evidence"],
          [Network, report.analysis ? "Source Map" : "Graph"],
        ].map(([Icon, label]) => {
          const Glyph = Icon as typeof BookOpen;
          return (
            <button
              key={String(label)}
              className={tab === label ? "active" : ""}
              onClick={() => setTab(String(label))}
            >
              <Glyph size={16} />
              {String(label)}
            </button>
          );
        })}
        <button
          className="download"
          onClick={download}
          aria-label="Download Markdown"
          title="Download Markdown"
        >
          <Download size={17} />
        </button>
      </div>
      {report.analysis && <ClaimReviewDrawer report={report} select={selectParagraph}/>}
      <div className={tab==="Source Map"?"analysis-split":undefined}>
      {tab==="Source Map" && report.analysis && <EvidenceMap report={report} select={selectParagraph}/>}
      {(tab === "Report" || tab === "Source Map") && (
        <article className="report-prose">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              li: ({node,children}) => <li {...anchor(node?.position?.start.line)}>{children}</li>,
              p: ({node,children}) => <p {...anchor(node?.position?.start.line)}>{children}</p>,
              img: () => null,
              a: ({ href, children }) => {
                const source = report.sources.find((s) => s.url === href);
                return source ? (
                  <button
                    className="citation"
                    onClick={() => {
                      setSelected(source.id);
                      setTab("Evidence");
                      setFilter("all");
                    }}
                  >
                    {children}
                  </button>
                ) : (
                  /^https?:\/\//i.test(href || "") ? <a href={href} target="_blank" rel="noreferrer">
                    {children}
                  </a> : <span>{children}</span>
                );
              },
            }}
          >
            {report.markdown}
          </ReactMarkdown>
        </article>
      )}
      </div>
      {report.analysis && tab==="Report" && <KnowledgeDelta report={report} select={selectParagraph}/>}
      {tab === "Graph" && (
        <div className="graph">
          <Scene
            sources={report.sources}
            selectedSourceId={selected}
            onSelectSource={(s) => setSelected(s.id)}
          />
        </div>
      )}
      {tab !== "Report" && active && (
        <div className="source-detail">
          <b>
            {active.id} Â· {active.title}
          </b>
          {active.document_id ? (
            <p>
              {active.redacted ? "Redacted passage · " : ""}
              {missing
                ? "This source is unavailable or has been deleted."
                : passage || "Loading passage…"}
            </p>
          ) : (
            <>
              {active.published_at && <p>Published {active.published_at}</p>}
              <p>{active.excerpt || active.snippet || "No saved web preview is available."}</p>
              {(active.excerpt || active.snippet)?.includes("[REDACTED_") && <small>Redacted source excerpt</small>}
              {/^https?:\/\//i.test(active.url) && (
                <a href={active.url} target="_blank" rel="noreferrer">
                  Open source <ExternalLink size={14} />
                </a>
              )}
            </>
          )}
          {!missing && report.findings?.filter(f => f.source_ids.includes(active.id)).map((f, index) => (
            <div key={index}>
              <strong>{f.claim}</strong>
              <p>{f.verified ? (active.redacted || f.quote?.includes("[REDACTED_") ? "Quote matched the redacted text." : "Exact quote matched in the supplied text.") : "Weak evidence · no exact quote match."}</p>
              {f.verified && f.quote && <blockquote>{f.quote}</blockquote>}
            </div>
          ))}
        </div>
      )}
      {tab === "Evidence" && (
        <>
          <label className="filter">
            Show sources{" "}
            <select value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="all">All sources</option>
              <option value="primary">Primary sources</option>
              <option value="read">Full text read</option>
            </select>
          </label>
          {filtered.length === 0 && <p>No sources match this filter.</p>}
          {filtered.map((s) => (
            <button
              key={s.id}
              className={
                "evidence-row " + (selected === s.id ? "selected" : "")
              }
              onClick={() => setSelected(s.id)}
            >
              <small>{s.id}</small>
              <span>
                {s.title}
                <em>
                  {s.domain} Â· {s.tier} Â·{" "}
                  {s.fetched ? "Full text read" : "Snippet only"}
                </em>
              </span>
            </button>
          ))}
        </>
      )}
    </section>
  );
}
