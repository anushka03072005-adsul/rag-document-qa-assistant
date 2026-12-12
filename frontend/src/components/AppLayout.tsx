import { NavLink, Outlet } from "react-router";
import { useAuth } from "../auth/AuthContext";
import { Logo, ThemeToggle } from "./theme";

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-full px-3.5 py-1.5 text-sm font-medium transition ${
    isActive ? "bg-brand-soft text-brand-text" : "text-fg-2 hover:bg-surface-2 hover:text-fg"
  }`;

export function AppLayout() {
  const { user, logout } = useAuth();
  const initial = user?.email?.[0]?.toUpperCase() ?? "?";
  return (
    <div className="flex h-dvh flex-col text-fg">
      <header className="flex shrink-0 items-center gap-3 border-b border-line bg-surface/75 px-4 py-2.5 backdrop-blur-md sm:gap-6 sm:px-6">
        <NavLink to="/" aria-label="DocMind home">
          <Logo />
        </NavLink>
        <nav className="flex gap-1">
          <NavLink to="/" end className={navClass}>
            Workspaces
          </NavLink>
          <NavLink to="/eval" className={navClass}>
            Evaluation
          </NavLink>
        </nav>
        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          <ThemeToggle />
          <span
            className="hidden h-9 w-9 items-center justify-center rounded-full bg-linear-to-br from-brand to-brand-2 text-sm font-semibold text-white sm:inline-flex"
            title={user?.email}
          >
            {initial}
          </span>
          <button onClick={logout} className="rounded-full px-3 py-1.5 text-sm font-medium text-fg-2 transition hover:bg-surface-2 hover:text-fg">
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
