import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { conversations } from "../api/endpoints";
import { streamAnswer } from "../api/stream";
import type { Citation, Message, RetrievalMode, Source } from "../api/types";
import { AnswerText } from "../components/AnswerText";
import { Button, EmptyState, ErrorBanner, Spinner } from "../components/ui";

/** The turn currently being streamed (not yet saved/re-fetched). */
interface PendingTurn {
  question: string;
  answer: string;
  sources: Source[];
  rewritten?: string;
  error?: string;
}

const MODES: { value: RetrievalMode; label: string }[] = [
  { value: "hybrid_rerank", label: "Hybrid + rerank" },
  { value: "hybrid", label: "Hybrid" },
  { value: "vector", label: "Vector only" },
];

export function ChatPage() {
  const { workspaceId = "", conversationId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [selected, setSelected] = useState<Citation | null>(null);

  const convs = useQuery({ queryKey: ["conversations", workspaceId], queryFn: () => conversations.list(workspaceId) });
  const remove = useMutation({
    mutationFn: (id: string) => conversations.remove(workspaceId, id),
    onSuccess: (_, id) => {
      queryClient.invalidateQueries({ queryKey: ["conversations", workspaceId] });
      if (id === conversationId) navigate(`/w/${workspaceId}/chat`);
    },
  });

  return (
    <div className="relative flex h-full">
      {/* Conversation sidebar (slides in on small screens) */}
      <aside
        className={`absolute inset-y-0 left-0 z-20 w-64 shrink-0 border-r border-line bg-surface/80 backdrop-blur-md transition-transform md:static md:translate-x-0 ${
          sidebarOpen ? "translate-x-0 shadow-xl" : "-translate-x-full"
        }`}
      >
        <div className="flex h-full flex-col">
          <div className="p-3">
            <Link
              to={`/w/${workspaceId}/chat`}
              onClick={() => setSidebarOpen(false)}
              className="block rounded-xl bg-linear-to-r from-brand to-brand-2 px-3 py-2.5 text-center text-sm font-semibold text-white shadow-md shadow-brand/25 transition hover:brightness-110"
            >
              + New chat
            </Link>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
            {convs.isPending ? (
              <div className="p-3">
                <Spinner />
              </div>
            ) : convs.isError ? (
              <ErrorBanner error={convs.error} onRetry={() => convs.refetch()} />
            ) : convs.data.length === 0 ? (
              <p className="px-2 text-sm text-muted">No conversations yet.</p>
            ) : (
              <ul className="space-y-0.5">
                {convs.data.map((c) => (
                  <li key={c.id} className="group flex items-center">
                    <Link
                      to={`/w/${workspaceId}/chat/${c.id}`}
                      onClick={() => setSidebarOpen(false)}
                      className={`min-w-0 flex-1 truncate rounded-lg px-3 py-2 text-sm transition ${
                        c.id === conversationId ? "bg-brand-soft font-semibold text-brand-text" : "text-fg-2 hover:bg-surface-2"
                      }`}
                      title={c.title}
                    >
                      {c.title}
                    </Link>
                    <button
                      aria-label={`Delete conversation ${c.title}`}
                      onClick={() => confirm("Delete this conversation?") && remove.mutate(c.id)}
                      className="ml-1 rounded px-1.5 text-subtle opacity-0 hover:text-danger group-hover:opacity-100 focus:opacity-100"
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </aside>
      {sidebarOpen && <div className="absolute inset-0 z-10 bg-black/20 md:hidden" onClick={() => setSidebarOpen(false)} />}

      <ChatThread
        key={conversationId ?? "new"}
        workspaceId={workspaceId}
        conversationId={conversationId}
        onOpenSidebar={() => setSidebarOpen(true)}
        onCite={setSelected}
      />

      {selected && <CitationPanel citation={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}

function ChatThread({
  workspaceId,
  conversationId,
  onOpenSidebar,
  onCite,
}: {
  workspaceId: string;
  conversationId?: string;
  onOpenSidebar: () => void;
  onCite: (c: Citation) => void;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<RetrievalMode>("hybrid_rerank");
  const [pending, setPending] = useState<PendingTurn | null>(null);
  const [streaming, setStreaming] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  const messages = useQuery({
    queryKey: ["messages", conversationId],
    queryFn: () => conversations.messages(workspaceId, conversationId!),
    enabled: Boolean(conversationId),
  });

  // Block body on purpose: newer browsers return a Promise from smooth scrollIntoView,
  // and React would try to call a returned value as the effect's cleanup and crash.
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.data, pending?.answer]);
  useEffect(() => () => abort.current?.abort(), []);

  // A question typed on the "new chat" screen is carried over after we create the
  // conversation (it arrives as navigation state); clear it so a reload doesn't resend it.
  const location = useLocation();
  const carried = (location.state as { ask?: string } | null)?.ask;
  const carriedSent = useRef(false);
  useEffect(() => {
    if (carried && conversationId && !carriedSent.current) {
      carriedSent.current = true;
      navigate(location.pathname, { replace: true, state: null });
      void ask(carried);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function ask(question: string) {
    if (!conversationId) {
      // First message: create the conversation, then continue on its URL.
      try {
        const conv = await conversations.create(workspaceId);
        queryClient.invalidateQueries({ queryKey: ["conversations", workspaceId] });
        navigate(`/w/${workspaceId}/chat/${conv.id}`, { state: { ask: question } });
      } catch (e) {
        setPending({ question, answer: "", sources: [], error: (e as Error).message });
      }
      return;
    }
    setStreaming(true);
    setPending({ question, answer: "", sources: [] });
    abort.current = new AbortController();
    try {
      await streamAnswer(
        workspaceId,
        conversationId,
        question,
        {
          onQuery: (q) => q.rewritten && setPending((p) => p && { ...p, rewritten: q.standalone_question }),
          onSources: (sources) => setPending((p) => p && { ...p, sources }),
          onToken: (t) => setPending((p) => p && { ...p, answer: p.answer + t }),
          onDone: async () => {
            await queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });
            queryClient.invalidateQueries({ queryKey: ["conversations", workspaceId] }); // title may change
            setPending(null);
          },
          onError: (message) => setPending((p) => p && { ...p, error: message }),
        },
        { mode, signal: abort.current.signal },
      );
    } catch (e) {
      if ((e as Error).name !== "AbortError") setPending((p) => p && { ...p, error: "Connection lost. Please try again." });
    } finally {
      setStreaming(false);
    }
  }

  function submit(e?: FormEvent) {
    e?.preventDefault();
    const q = input.trim();
    if (!q || streaming) return;
    setInput("");
    void ask(q);
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) submit(e);
  }

  const shown = messages.data ?? [];
  return (
    <section className="flex min-w-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-line bg-surface px-3 py-2 md:hidden">
        <Button variant="ghost" className="px-2 py-1" onClick={onOpenSidebar}>
          ☰ Conversations
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-8">
        <div className="mx-auto max-w-3xl space-y-6">
          {messages.isError && <ErrorBanner error={messages.error} onRetry={() => messages.refetch()} />}
          {conversationId && messages.isPending && <Spinner />}
          {!conversationId && !pending && (
            <EmptyState title="Ask a question about this workspace's documents">
              Answers cite the document and page they came from. Click a citation to see the passage.
            </EmptyState>
          )}
          {shown.map((m) => (
            <MessageBubble key={m.id} message={m} onCite={onCite} />
          ))}
          {pending && <PendingBubble turn={pending} streaming={streaming} />}
          <div ref={bottom} />
        </div>
      </div>

      <form onSubmit={submit} className="px-4 pt-2 pb-4 sm:px-8">
        <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-line bg-surface p-2 shadow-lg shadow-brand/5 focus-within:border-brand focus-within:ring-4 focus-within:ring-brand-ring/30">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKey}
            rows={1}
            maxLength={4000}
            placeholder="Ask about your documents…  (Enter to send, Shift+Enter for a new line)"
            aria-label="Question"
            className="max-h-40 min-h-[2.5rem] flex-1 resize-none bg-transparent px-2 py-2 text-sm text-fg outline-none placeholder:text-subtle"
          />
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as RetrievalMode)}
            aria-label="Retrieval mode"
            title="Retrieval mode"
            className="hidden rounded-xl border border-line bg-surface-2 px-2 py-2 text-xs font-medium text-fg-2 outline-none sm:block"
          >
            {MODES.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
          {streaming ? (
            <Button type="button" variant="secondary" onClick={() => abort.current?.abort()}>
              Stop
            </Button>
          ) : (
            <Button type="submit" disabled={!input.trim()}>
              Send
            </Button>
          )}
        </div>
      </form>
    </section>
  );
}

function MessageBubble({ message, onCite }: { message: Message; onCite: (c: Citation) => void }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-linear-to-br from-brand to-brand-2 px-4 py-2.5 text-sm text-white shadow-md shadow-brand/20">
          {message.content}
        </div>
      </div>
    );
  }
  return (
    <div className="rounded-2xl rounded-bl-md border border-line bg-surface px-5 py-4 text-sm text-fg shadow-sm">
      <AnswerText text={message.content} citations={message.citations ?? []} onCite={onCite} />
      {message.latency_ms != null && (
        <div className="mt-2 text-xs text-subtle">{(message.latency_ms / 1000).toFixed(1)} s</div>
      )}
    </div>
  );
}

function PendingBubble({ turn, streaming }: { turn: PendingTurn; streaming: boolean }) {
  return (
    <>
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-linear-to-br from-brand to-brand-2 px-4 py-2.5 text-sm text-white shadow-md shadow-brand/20">
          {turn.question}
        </div>
      </div>
      <div className="rounded-2xl rounded-bl-md border border-line bg-surface px-5 py-4 text-sm text-fg shadow-sm">
        {turn.rewritten && <div className="mb-2 text-xs text-subtle">Searching for: “{turn.rewritten}”</div>}
        {turn.answer ? (
          // Citations become clickable once the answer is saved and verified.
          <div className="whitespace-pre-wrap break-words leading-relaxed">{turn.answer}</div>
        ) : (
          streaming && (
            <div className="flex items-center gap-2 text-muted">
              <Spinner className="h-4 w-4" />
              {turn.sources.length ? `Read ${turn.sources.length} passages, writing answer…` : "Searching documents…"}
            </div>
          )
        )}
        {turn.error && (
          <div className="mt-2">
            <ErrorBanner error={turn.error} />
          </div>
        )}
      </div>
    </>
  );
}

function CitationPanel({ citation, onClose }: { citation: Citation; onClose: () => void }) {
  useEffect(() => {
    const onEsc = (e: globalThis.KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [onClose]);
  return (
    <aside
      role="dialog"
      aria-label="Citation"
      className="absolute inset-y-0 right-0 z-30 flex w-full max-w-sm flex-col border-l border-line bg-surface shadow-xl lg:static lg:shadow-none"
    >
      <div className="flex items-start justify-between gap-2 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <div className="truncate text-sm font-medium" title={citation.filename}>
            {citation.filename}
          </div>
          <div className="text-xs text-muted">Page {citation.page_number}</div>
        </div>
        <button onClick={onClose} aria-label="Close" className="rounded px-2 text-lg leading-none text-subtle hover:text-fg-2">
          ×
        </button>
      </div>
      <blockquote className="m-4 whitespace-pre-wrap border-l-4 border-brand-ring pl-3 text-sm leading-relaxed text-fg-2">
        {citation.snippet}
      </blockquote>
    </aside>
  );
}
