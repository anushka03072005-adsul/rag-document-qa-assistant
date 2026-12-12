import { NavLink, Outlet, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { workspaces } from "../api/endpoints";
import { ErrorBanner } from "../components/ui";

const tabClass = ({ isActive }: { isActive: boolean }) =>
  `border-b-2 px-1 pb-2.5 text-sm font-semibold transition ${isActive ? "border-brand text-brand-text" : "border-transparent text-muted hover:text-fg"}`;

/** Header + Chat/Documents tabs for one workspace. A non-member gets the API's 404. */
export function WorkspaceLayout() {
  const { workspaceId = "" } = useParams();
  const ws = useQuery({ queryKey: ["workspace", workspaceId], queryFn: () => workspaces.get(workspaceId) });

  if (ws.isError) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <ErrorBanner error={ws.error} />
      </div>
    );
  }
  return (
    <div className="flex h-full flex-col">
      <div className="shrink-0 border-b border-line bg-surface/70 px-4 pt-4 backdrop-blur-md sm:px-6">
        <h1 className="truncate text-xl font-bold tracking-tight">{ws.data?.name ?? "…"}</h1>
        <nav className="mt-2 flex gap-5">
          <NavLink to="chat" className={tabClass}>
            Chat
          </NavLink>
          <NavLink to="documents" className={tabClass}>
            Documents
          </NavLink>
        </nav>
      </div>
      <div className="min-h-0 flex-1">
        <Outlet />
      </div>
    </div>
  );
}
