import { useRef, useState, type DragEvent } from "react";
import { useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { documents, workspaces } from "../api/endpoints";
import type { DocumentItem, DocumentStatus } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Button, EmptyState, ErrorBanner, FullPageSpinner, Spinner, formatBytes } from "../components/ui";

const MAX_MB = 25; // matches the backend's MAX_UPLOAD_MB default

const STATUS_STYLE: Record<DocumentStatus, string> = {
  queued: "bg-surface-2 text-fg-2",
  processing: "bg-warn-soft text-warn-text",
  ready: "bg-ok-soft text-ok-text",
  failed: "bg-danger-soft text-danger-text",
};

export function DocumentsPage() {
  const { workspaceId = "" } = useParams();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const key = ["documents", workspaceId];

  const ws = useQuery({ queryKey: ["workspace", workspaceId], queryFn: () => workspaces.get(workspaceId) });
  const docs = useQuery({
    queryKey: key,
    queryFn: () => documents.list(workspaceId),
    // Live status: poll every 2 s while anything is still being ingested by the worker.
    refetchInterval: (q) =>
      q.state.data?.some((d) => d.status === "queued" || d.status === "processing") ? 2000 : false,
  });

  const [uploadErrors, setUploadErrors] = useState<string[]>([]);
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const errors: string[] = [];
      for (const file of files) {
        // Check here for quick feedback; the server enforces the same rules.
        if (!file.name.toLowerCase().endsWith(".pdf")) errors.push(`${file.name}: only PDF files are supported.`);
        else if (file.size > MAX_MB * 1024 * 1024) errors.push(`${file.name}: larger than ${MAX_MB} MB.`);
        else {
          try {
            await documents.upload(workspaceId, file);
          } catch (e) {
            errors.push(`${file.name}: ${(e as Error).message}`);
          }
          queryClient.invalidateQueries({ queryKey: key });
        }
      }
      setUploadErrors(errors);
    },
  });

  const remove = useMutation({
    mutationFn: (id: string) => documents.remove(workspaceId, id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
  });

  const canDelete = (d: DocumentItem) => ws.data?.role === "owner" || d.uploaded_by === user?.id;

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-6 sm:px-6">
      <DropZone busy={upload.isPending} onFiles={(files) => upload.mutate(files)} />
      {uploadErrors.length > 0 && <ErrorBanner error={uploadErrors.join(" ")} />}
      <ErrorBanner error={remove.error} />

      {docs.isPending ? (
        <FullPageSpinner />
      ) : docs.isError ? (
        <ErrorBanner error={docs.error} onRetry={() => docs.refetch()} />
      ) : docs.data.length === 0 ? (
        <EmptyState title="No documents yet">Upload PDFs above. Once they are “ready” you can ask questions in Chat.</EmptyState>
      ) : (
        <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface shadow-sm">
          {docs.data.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-4 transition hover:bg-surface-2/60">
              <span aria-hidden className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-danger-soft text-[10px] font-bold text-danger-text">PDF</span>
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium" title={d.filename}>
                  {d.filename}
                </div>
                <div className="text-xs text-muted">
                  {formatBytes(d.size_bytes)}
                  {d.page_count != null && ` · ${d.page_count} pages`}
                  {d.status === "ready" && ` · ${d.chunk_count} chunks`}
                  {d.error && <span className="text-danger"> · {d.error}</span>}
                </div>
              </div>
              <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${STATUS_STYLE[d.status]}`}>
                {(d.status === "queued" || d.status === "processing") && <Spinner className="h-3 w-3" />}
                {d.status}
              </span>
              {canDelete(d) && (
                <Button
                  variant="danger"
                  className="px-2 py-1"
                  loading={remove.isPending && remove.variables === d.id}
                  onClick={() => confirm(`Delete “${d.filename}”? Its chunks are removed from search.`) && remove.mutate(d.id)}
                >
                  Delete
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function DropZone({ busy, onFiles }: { busy: boolean; onFiles: (files: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  function drop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    if (!busy && e.dataTransfer.files.length) onFiles(Array.from(e.dataTransfer.files));
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-12 text-center transition ${
        over ? "scale-[1.01] border-brand bg-brand-soft" : "border-line-strong bg-surface/70 backdrop-blur-sm"
      }`}
    >
      {busy ? (
        <div className="flex items-center gap-2 text-sm text-fg-2">
          <Spinner /> Uploading…
        </div>
      ) : (
        <>
          <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-linear-to-br from-brand to-brand-2 text-white shadow-lg shadow-brand/25">
            <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M12 16V4M7 9l5-5 5 5" />
              <path d="M20 16v3a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-3" />
            </svg>
          </div>
          <p className="text-base font-semibold text-fg">Drop PDFs here</p>
          <p className="text-sm text-muted">or pick them from your computer</p>
          <Button variant="secondary" className="mt-3" onClick={() => input.current?.click()}>
            Choose files
          </Button>
          <p className="mt-2 text-xs text-subtle">PDF only, up to {MAX_MB} MB each</p>
        </>
      )}
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        hidden
        onChange={(e) => {
          if (e.target.files?.length) onFiles(Array.from(e.target.files));
          e.target.value = "";
        }}
      />
    </div>
  );
}
