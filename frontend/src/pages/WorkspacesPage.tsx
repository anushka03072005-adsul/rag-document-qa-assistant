import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { workspaces } from "../api/endpoints";
import { Button, EmptyState, ErrorBanner, FullPageSpinner, inputClass } from "../components/ui";

export function WorkspacesPage() {
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: ["workspaces"], queryFn: workspaces.list });
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: workspaces.create,
    onSuccess: () => {
      setName("");
      queryClient.invalidateQueries({ queryKey: ["workspaces"] });
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (name.trim()) create.mutate(name.trim());
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
      <h1 className="text-3xl font-bold tracking-tight">
        Your <span className="text-gradient">workspaces</span>
      </h1>
      <p className="mt-1 text-sm text-muted">
        A workspace holds a set of documents. Questions only search the documents in their own workspace.
      </p>

      <form onSubmit={submit} className="mt-6 flex gap-2 rounded-2xl border border-line bg-surface p-2 shadow-sm">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="New workspace name"
          maxLength={120}
          className={`${inputClass} border-transparent shadow-none focus:ring-0`}
          aria-label="New workspace name"
        />
        <Button type="submit" loading={create.isPending} disabled={!name.trim()}>
          + Create
        </Button>
      </form>
      <div className="mt-3">
        <ErrorBanner error={create.error} />
      </div>

      <div className="mt-6">
        {list.isPending ? (
          <FullPageSpinner />
        ) : list.isError ? (
          <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
        ) : list.data.length === 0 ? (
          <EmptyState title="No workspaces yet">Create one above, then upload PDFs into it.</EmptyState>
        ) : (
          <ul className="grid gap-4 sm:grid-cols-2">
            {list.data.map((ws) => (
              <li key={ws.id}>
                <Link
                  to={`/w/${ws.id}/chat`}
                  className="group flex items-center gap-4 rounded-2xl border border-line bg-surface p-5 shadow-sm transition hover:-translate-y-0.5 hover:border-brand hover:shadow-lg hover:shadow-brand/10"
                >
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-linear-to-br from-brand to-brand-2 text-lg font-bold text-white shadow-md shadow-brand/25">
                    {ws.name.trim()[0]?.toUpperCase() ?? "W"}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold text-fg">{ws.name}</span>
                    <span className="mt-0.5 block text-xs text-muted">
                      {ws.role === "owner" ? "Owner" : "Member"} · created {new Date(ws.created_at).toLocaleDateString()}
                    </span>
                  </span>
                  <span aria-hidden className="text-subtle transition group-hover:translate-x-0.5 group-hover:text-brand-text">→</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
