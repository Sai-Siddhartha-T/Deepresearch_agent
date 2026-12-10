import { useEffect, useRef, useState } from "react";
import type { NotebookReport, ResearchApiEvent, ResearchDepth, ResearchModelPreference } from "@/types/research";
import type { Attachment, SourceMode } from "./useAttachments";
import { workspaceApi } from "./workspaceApi";

type RunOptions = {
  query: string;
  depth: ResearchDepth;
  model: ResearchModelPreference;
  sourceMode: SourceMode;
  sourceProjectId: string;
  attachments: Attachment[];
  setNotice: (message: string) => void;
  onReport: (report: NotebookReport) => void;
  onProjectRun: (project: string, run: string) => void;
};
export function useResearchRun({ query, depth, model, sourceMode, sourceProjectId, attachments,
  setNotice, onReport, onProjectRun }: RunOptions) {
  const [running, setRunning] = useState(false);
  const [trace, setTrace] = useState<string[]>([]);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  function stop() {
    controller.current?.abort();
    controller.current = null;
    setRunning(false);
    setNotice("Research stopped. Your question is ready to edit.");
  }
  async function run() {
    const question = query.trim();
    if (!question || running || controller.current) return;
    if (sourceMode !== "web") {
      if (!sourceProjectId || !attachments.length) {
        setNotice("Attach at least one file or folder before choosing a file source mode.");
        return;
      }
      if (attachments.some((item) => item.status !== "ready")) {
        setNotice("Wait for every attached document to finish indexing before researching.");
        return;
      }
      const session = new AbortController();
      controller.current = session;
      setRunning(true);
      setNotice("");
      try {
        const started = await workspaceApi<{ id: string }>(
          `/api/workspace/projects/${sourceProjectId}/runs`,
          "POST",
          {
            query: question,
            depth,
            mode: sourceMode,
            folder_id: null,
            document_ids: attachments.map((item) => item.id),
            include_subfolders: true,
            cloud_documents: false,
          },
        );
        if (session.signal.aborted) {
          try {
            await workspaceApi(`/api/workspace/projects/${sourceProjectId}/runs/${started.id}/cancel`, "POST");
          } catch {
            setNotice("Could not confirm cancellation. Check the run in Projects.");
          }
          return;
        }
        onProjectRun(sourceProjectId, started.id);
      } catch (error) {
        if (!session.signal.aborted) setNotice(
          error instanceof Error ? error.message : "File research could not start.",
        );
      } finally {
        if (controller.current === session) {
          controller.current = null;
          setRunning(false);
        }
      }
      return;
    }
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
          model_preference: model,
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
            analysis: item.report?.analysis,
            sources: item.report?.sources || [],
            stats: item.report?.stats,
          };
          onReport(entry);
          finished = true;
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

  return { running, trace, clearTrace: () => setTrace([]), run, stop };
}
