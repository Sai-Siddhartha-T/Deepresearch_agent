import { useEffect, useRef, useState } from "react";
import { workspaceApi } from "./workspaceApi";

export type SourceMode = "web" | "files" | "hybrid";
export type Attachment = {
  id: string;
  name: string;
  status: string;
  error?: string;
};
type SourceProject = {
  id: string;
  name: string;
  folders: { id: string; name: string; folder_id: string | null }[];
  documents: Attachment[];
};
export function useAttachments(query: string, setNotice: (message: string) => void) {
  const [sourceMode, setSourceMode] = useState<SourceMode>("web");
  const [sourceProjectId, setSourceProjectId] = useState("");
  const [sourceProjectName, setSourceProjectName] = useState("");
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [uploadingSources, setUploadingSources] = useState(false);
  const uploadLock = useRef(false);
  const attachmentsRef = useRef<Attachment[]>([]);
  attachmentsRef.current = attachments;
  const indexingSources = attachments.some((item) =>
    ["queued", "parsing", "indexing"].includes(item.status),
  );
  const [retryBatch, setRetryBatch] = useState<{ files: File[]; preserveFolders: boolean } | null>(null);
  useEffect(() => {
    if (!sourceProjectId || !indexingSources) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refreshStatuses() {
      try {
        const project = await workspaceApi<SourceProject>(
          `/api/workspace/projects/${sourceProjectId}`,
        );
        const documents = new Map(
          project.documents.map((document) => [document.id, document]),
        );
        const updated = attachmentsRef.current.map((item) => {
          const document = documents.get(item.id);
          return document
            ? {
                ...item,
                status: document.status,
                error: document.error,
              }
            : { ...item, status: "failed", error: "Document is no longer available." };
        });
        if (!active) return;
        setAttachments(updated);
        if (updated.some((item) =>
          ["queued", "parsing", "indexing"].includes(item.status),
        )) {
          timer = setTimeout(refreshStatuses, 900);
        }
      } catch (error) {
        if (!active) return;
        setNotice(
          `Could not refresh source status: ${error instanceof Error ? error.message : String(error)}`,
        );
        timer = setTimeout(refreshStatuses, 1800);
      }
    }
    timer = setTimeout(refreshStatuses, 500);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [sourceProjectId, indexingSources]);

  async function attachSourceFiles(files: File[], preserveFolders = false) {
    if (!files.length || uploadLock.current) return;
    if (files.length + attachmentsRef.current.length > 60) {
      setNotice("Attach no more than 60 files to one research run.");
      return;
    }
    uploadLock.current = true;
    setUploadingSources(true);
    setNotice("");
    let completed = 0;
    setRetryBatch(null);
    try {
      let projectId = sourceProjectId;
      if (!projectId) {
        const created = await workspaceApi<{ id: string; name: string }>(
          "/api/workspace/projects",
          "POST",
          { name: query.trim().slice(0, 145) || "Studio source attachments" },
        );
        projectId = created.id;
        setSourceProjectId(created.id);
        setSourceProjectName(created.name);
      }
      const project = await workspaceApi<SourceProject>(
        `/api/workspace/projects/${projectId}`,
      );
      const folderIds = new Map(
        project.folders.map((folder) => [
          `${folder.folder_id || ""}/${folder.name}`,
          folder.id,
        ]),
      );
      setSourceMode("files");
      for (const file of files) {
        let folderId: string | null = null;
        const relative = preserveFolders
          ? file.webkitRelativePath.split("/").filter(Boolean)
          : [];
        for (const segment of relative.slice(1, -1)) {
          const key = `${folderId || ""}/${segment}`;
          let childId: string | undefined = folderIds.get(key);
          if (!childId) {
            const createdFolder: { id: string } = await workspaceApi(
              `/api/workspace/projects/${projectId}/folders`,
              "POST",
              { name: segment, folder_id: folderId },
            );
            childId = createdFolder.id;
            folderIds.set(key, childId);
          }
          folderId = childId;
        }
        const form = new FormData();
        form.append("file", file);
        if (folderId) form.append("folder_id", folderId);
        const uploaded = await workspaceApi<{
          id: string;
          status: string;
        }>(`/api/workspace/projects/${projectId}/documents`, "POST", form);
        setAttachments((current) => {
          const existing = current.find((item) => item.id === uploaded.id);
          const next = {
            id: uploaded.id,
            name: file.name,
            status: uploaded.status,
          };
          return existing
            ? current.map((item) =>
                item.id === uploaded.id ? { ...item, ...next } : item,
              )
            : [...current, next];
        });
        completed++;
      }
    } catch (error) {
      setRetryBatch({ files: files.slice(completed), preserveFolders });
      setNotice(
        error instanceof Error ? error.message : "Could not attach the selected sources.",
      );
    } finally {
      uploadLock.current = false;
      setUploadingSources(false);
    }
  }
  function removeAttachment(id: string) {
    setAttachments(current => current.filter(item => item.id !== id));
  }
  return { sourceMode, setSourceMode, sourceProjectId, sourceProjectName, attachments,
    uploadingSources, attachSourceFiles, removeAttachment,
    retryUpload: retryBatch ? () => attachSourceFiles(retryBatch.files, retryBatch.preserveFolders) : null };
}
