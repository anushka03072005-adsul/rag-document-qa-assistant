import { NavLink, Outlet } from "react-router";
import { useAuth } from "../auth/AuthContext";

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-3 py-1.5 text-sm font-medium ${isActive ? "bg-slate-100 text-slate-900" : "text-slate-600 hover:text-slate-900"}`;

export function AppLayout() {
  const { user, logout } = useAuth();
  return (
    <div className="flex h-dvh flex-col bg-slate-50 text-slate-900">
      <header className="flex shrink-0 items-center gap-4 border-b border-slate-200 bg-white px-4 py-2.5 sm:px-6">
        <NavLink to="/" className="text-lg font-semibold tracking-tight">
          Doc<span className="text-indigo-600">Mind</span>
        </NavLink>
        <nav className="flex gap-1">
          <NavLink to="/" end className={navClass}>
            Workspaces
          </NavLink>
          <NavLink to="/eval" className={navClass}>
            Evaluation
          </NavLink>
        </nav>
        <div className="ml-auto flex items-center gap-3 text-sm">
          <span className="hidden text-slate-500 sm:inline">{user?.email}</span>
          <button onClick={logout} className="font-medium text-slate-600 hover:text-slate-900">
            Sign out
          </button>
        </div>
      </header>
      <main className="min-h-0 flex-1 overflow-auto">
        <Outlet />
      </main>
    </div>
  );
}
