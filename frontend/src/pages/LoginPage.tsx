import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { useAuth } from "../auth/AuthContext";
import { Button, ErrorBanner, inputClass } from "../components/ui";
import { Logo, ThemeToggle } from "../components/theme";

export function LoginPage() {
  const { user, login, register } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/";
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={from} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await (mode === "login" ? login(email, password) : register(email, password));
      navigate(from, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      {/* Brand panel: what DocMind does, with its measured results */}
      <aside className="relative hidden overflow-hidden bg-linear-to-br from-[#4c2bd9] via-[#7c3aed] to-[#c026d3] p-12 text-white lg:flex lg:flex-col">
        <div aria-hidden className="absolute -top-24 -right-24 h-96 w-96 rounded-full bg-white/10 blur-3xl" />
        <div aria-hidden className="absolute -bottom-32 -left-20 h-96 w-96 rounded-full bg-fuchsia-300/20 blur-3xl" />
        <div className="relative flex items-center gap-2.5 text-xl font-bold tracking-tight">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-white/15 ring-1 ring-white/25">📄</span>
          DocMind
        </div>
        <div className="relative my-auto max-w-md">
          <h1 className="text-4xl leading-tight font-bold tracking-tight">Ask your PDFs anything. Get answers that cite the page.</h1>
          <p className="mt-4 text-white/80">
            Hybrid search, a cross-encoder reranker and streamed answers with verified citations, measured on a 47-question golden set.
          </p>
          <dl className="mt-10 grid grid-cols-3 gap-4">
            {[
              ["72.7%", "Hit@1", "up from 47.7%"],
              ["0.976", "Faithfulness", "up from 0.861"],
              ["90.9%", "Hit@5", "up from 81.8%"],
            ].map(([v, k, d]) => (
              <div key={k} className="rounded-2xl bg-white/10 p-4 ring-1 ring-white/20 backdrop-blur-sm">
                <dt className="text-xs text-white/70">{k}</dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums">{v}</dd>
                <dd className="text-[11px] text-white/60">{d}</dd>
              </div>
            ))}
          </dl>
        </div>
        <p className="relative text-xs text-white/60">FastAPI · Postgres + pgvector · Celery · React</p>
      </aside>

      <div className="relative flex items-center justify-center px-4 py-10">
        <ThemeToggle className="absolute top-4 right-4" />
        <div className="w-full max-w-sm">
          <div className="mb-8 flex flex-col items-center text-center">
            <Logo size="lg" />
            <p className="mt-3 text-sm text-muted">Ask questions about your PDFs, with cited answers.</p>
          </div>
          <form onSubmit={submit} className="space-y-4 rounded-2xl border border-line bg-surface p-7 shadow-xl shadow-brand/5">
            <div>
              <h2 className="text-xl font-semibold">{mode === "login" ? "Welcome back" : "Create your account"}</h2>
              <p className="mt-0.5 text-sm text-muted">{mode === "login" ? "Sign in to your workspaces." : "It takes ten seconds."}</p>
            </div>
            <ErrorBanner error={error} />
            <label className="block text-sm">
              <span className="mb-1.5 block font-medium text-fg-2">Email</span>
              <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className={inputClass} placeholder="you@example.com" />
            </label>
            <label className="block text-sm">
              <span className="mb-1.5 block font-medium text-fg-2">Password</span>
              <input
                type="password"
                required
                minLength={mode === "register" ? 8 : undefined}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={inputClass}
                placeholder="••••••••"
              />
              {mode === "register" && <span className="mt-1 block text-xs text-muted">At least 8 characters.</span>}
            </label>
            <Button type="submit" loading={busy} className="w-full py-2.5">
              {mode === "login" ? "Sign in" : "Create account"}
            </Button>
          </form>
          <p className="mt-5 text-center text-sm text-fg-2">
            {mode === "login" ? "New here? " : "Already have an account? "}
            <button
              className="font-semibold text-brand-text hover:underline"
              onClick={() => {
                setMode(mode === "login" ? "register" : "login");
                setError(null);
              }}
            >
              {mode === "login" ? "Create an account" : "Sign in"}
            </button>
          </p>
        </div>
      </div>
    </div>
  );
}
