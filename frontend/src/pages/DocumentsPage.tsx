import { useRef, useState, type DragEvent } from "react";
import { useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { documents, workspaces } from "../api/endpoints";
import type { DocumentItem, DocumentStatus } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Button, EmptyState, ErrorBanner, FullPageSpinner, Spinner, formatBytes } from "../components/ui";

const MAX_MB = 25; // matches the backend's MAX_UPLOAD_MB default

const STATUS_STYLE: Record<DocumentStatus, string> = {
  queued: "bg-slate-100 text-slate-700",
  processing: "bg-amber-100 text-amber-800",
  ready: "bg-emerald-100 text-emerald-800",
  failed: "bg-red-100 text-red-800",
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
        <ul className="divide-y divide-slate-200 overflow-hidden rounded-xl border border-slate-200 bg-white">
          {docs.data.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium" title={d.filename}>
                  {d.filename}
                </div>
                <div className="text-xs text-slate-500">
                  {formatBytes(d.size_bytes)}
                  {d.page_count != null && ` · ${d.page_count} pages`}
                  {d.status === "ready" && ` · ${d.chunk_count} chunks`}
                  {d.error && <span className="text-red-600"> · {d.error}</span>}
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
      className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition ${
        over ? "border-indigo-500 bg-indigo-50" : "border-slate-300 bg-white"
      }`}
    >
      {busy ? (
        <div className="flex items-center gap-2 text-sm text-slate-600">
          <Spinner /> Uploading…
        </div>
      ) : (
        <>
          <p className="text-sm text-slate-600">Drag and drop PDFs here, or</p>
          <Button variant="secondary" className="mt-3" onClick={() => input.current?.click()}>
            Choose files
          </Button>
          <p className="mt-2 text-xs text-slate-400">PDF only, up to {MAX_MB} MB each</p>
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
