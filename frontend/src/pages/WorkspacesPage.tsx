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
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Workspaces</h1>
      <p className="mt-1 text-sm text-slate-500">
        A workspace holds a set of documents. Questions only search the documents in their own workspace.
      </p>

      <form onSubmit={submit} className="mt-6 flex gap-2">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="New workspace name"
          maxLength={120}
          className={inputClass}
          aria-label="New workspace name"
        />
        <Button type="submit" loading={create.isPending} disabled={!name.trim()}>
          Create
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
          <ul className="grid gap-3 sm:grid-cols-2">
            {list.data.map((ws) => (
              <li key={ws.id}>
                <Link
                  to={`/w/${ws.id}/chat`}
                  className="block rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-indigo-300 hover:shadow"
                >
                  <div className="font-medium">{ws.name}</div>
                  <div className="mt-1 text-xs text-slate-500">
                    {ws.role === "owner" ? "Owner" : "Member"} · created {new Date(ws.created_at).toLocaleDateString()}
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
