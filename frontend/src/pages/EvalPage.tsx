import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { evals } from "../api/endpoints";
import type { EvalRun } from "../api/types";
import { EmptyState, ErrorBanner, FullPageSpinner } from "../components/ui";

// Configs in their natural order: old system first, shipped config last.
const CONFIGS: { name: string; label: string }[] = [
  { name: "baseline", label: "Baseline (legacy FAISS)" },
  { name: "vector", label: "Vector (pgvector)" },
  { name: "hybrid", label: "Hybrid (vector + keyword, RRF)" },
  { name: "hybrid_rerank", label: "Hybrid + rerank" },
];
const SHIPPED = "hybrid_rerank";

type Fmt = "pct" | "score" | "sec";
interface MetricDef {
  key: string;
  label: string;
  fmt: Fmt;
  higherIsBetter: boolean;
  help: string;
}
const METRICS: MetricDef[] = [
  { key: "hit@5", label: "Hit@5", fmt: "pct", higherIsBetter: true, help: "Correct page among the top 5 retrieved chunks" },
  { key: "hit@1", label: "Hit@1", fmt: "pct", higherIsBetter: true, help: "Correct page ranked first" },
  { key: "mrr@5", label: "MRR@5", fmt: "score", higherIsBetter: true, help: "Mean of 1/rank of the first correct chunk" },
  { key: "faithfulness", label: "Faithfulness", fmt: "score", higherIsBetter: true, help: "Share of answer claims supported by the retrieved text (RAGAS)" },
  { key: "answer_relevancy", label: "Answer relevancy", fmt: "score", higherIsBetter: true, help: "How directly the answer addresses the question (RAGAS)" },
  { key: "context_recall", label: "Context recall", fmt: "score", higherIsBetter: true, help: "Share of the reference answer's facts in the retrieved text (RAGAS)" },
  { key: "false_idk", label: "Wrong “not found”", fmt: "pct", higherIsBetter: false, help: "Answerable questions the system refused" },
  { key: "latency_p50_ms", label: "Latency p50", fmt: "sec", higherIsBetter: false, help: "Median end-to-end answer time" },
];
const CHART_METRICS = ["hit@5", "hit@1", "mrr@5", "faithfulness", "latency_p50_ms"];
const KPI_METRICS = ["hit@5", "mrr@5", "faithfulness", "latency_p50_ms"];

const num = (run: EvalRun | undefined, key: string): number | null => {
  const v = run?.metrics[key];
  return typeof v === "number" ? v : null;
};

function format(v: number | null, fmt: Fmt): string {
  if (v == null) return "–";
  if (fmt === "pct") return `${(v * 100).toFixed(1)}%`;
  if (fmt === "sec") return `${(v / 1000).toFixed(1)} s`;
  return v.toFixed(3);
}

function formatDelta(d: number, fmt: Fmt): string {
  const sign = d > 0 ? "+" : d < 0 ? "−" : "±";
  const a = Math.abs(d);
  if (fmt === "pct") return `${sign}${(a * 100).toFixed(1)} pts`;
  if (fmt === "sec") return `${sign}${(a / 1000).toFixed(1)} s`;
  return `${sign}${a.toFixed(3)}`;
}

export function EvalPage() {
  const runs = useQuery({ queryKey: ["eval-runs"], queryFn: evals.runs });
  const [chartKey, setChartKey] = useState("hit@5");

  const byName = new Map((runs.data ?? []).map((r) => [r.name, r]));
  const present = CONFIGS.filter((c) => byName.has(c.name));

  return (
    <div className="viz-root mx-auto max-w-5xl space-y-8 px-4 py-8 sm:px-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Evaluation</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-500">
          Every configuration answered the same 47-question golden set over 4 PDFs. Retrieval is scored against the known source page;
          answer quality is judged with RAGAS. Full method and analysis: <code className="text-xs">eval/RESULTS.md</code>.
        </p>
      </div>

      {runs.isPending ? (
        <FullPageSpinner />
      ) : runs.isError ? (
        <ErrorBanner error={runs.error} onRetry={() => runs.refetch()} />
      ) : present.length === 0 ? (
        <EmptyState title="No evaluation runs yet">
          Run <code>python eval/report.py --save-db</code> after the eval scripts to populate this page.
        </EmptyState>
      ) : (
        <>
          <KpiRow baseline={byName.get("baseline")} shipped={byName.get(SHIPPED)} />
          <MetricChart chartKey={chartKey} onChange={setChartKey} configs={present} byName={byName} />
          <MetricTable configs={present} byName={byName} />
        </>
      )}
    </div>
  );
}

function KpiRow({ baseline, shipped }: { baseline?: EvalRun; shipped?: EvalRun }) {
  if (!shipped) return null;
  return (
    <section aria-label="Headline results" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {KPI_METRICS.map((key) => {
        const m = METRICS.find((x) => x.key === key)!;
        const now = num(shipped, key);
        const before = num(baseline, key);
        const delta = now != null && before != null ? now - before : null;
        const better = delta != null && delta !== 0 && (delta > 0) === m.higherIsBetter;
        return (
          <div key={key} className="rounded-xl border border-slate-200 bg-white p-4" title={m.help}>
            <div className="text-xs font-medium text-slate-500">{m.label}</div>
            <div className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{format(now, m.fmt)}</div>
            {delta != null && (
              <div className="mt-1 flex items-center gap-1 text-xs text-slate-600">
                {/* direction arrow + words, so the change never relies on color alone */}
                <span aria-hidden className={better ? "text-emerald-700" : delta === 0 ? "text-slate-400" : "text-red-700"}>
                  {delta === 0 ? "■" : better ? "▲" : "▼"}
                </span>
                <span className="tabular-nums">{formatDelta(delta, m.fmt)}</span>
                <span className="text-slate-400">vs baseline</span>
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}

function MetricChart({
  chartKey,
  onChange,
  configs,
  byName,
}: {
  chartKey: string;
  onChange: (k: string) => void;
  configs: typeof CONFIGS;
  byName: Map<string, EvalRun>;
}) {
  const m = METRICS.find((x) => x.key === chartKey)!;
  const [hover, setHover] = useState<string | null>(null);
  const values = configs.map((c) => ({ ...c, v: num(byName.get(c.name), m.key) }));
  const max = m.fmt === "sec" ? Math.max(...values.map((x) => x.v ?? 0), 1) : 1; // ratios share a fixed 0–1 axis
  const ticks = m.fmt === "sec" ? niceTicks(max) : [0, 0.25, 0.5, 0.75, 1];
  const axisMax = ticks[ticks.length - 1];

  return (
    <section aria-labelledby="chart-title" className="rounded-xl border border-slate-200 bg-white p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <h2 id="chart-title" className="font-medium text-slate-900">
            {m.label} by configuration
          </h2>
          <p className="text-xs text-slate-500">
            {m.help}. {m.higherIsBetter ? "Higher is better." : "Lower is better."}
          </p>
        </div>
        {/* One metric at a time: these have different scales and never share an axis. */}
        <div role="radiogroup" aria-label="Metric" className="flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1">
          {CHART_METRICS.map((k) => (
            <button
              key={k}
              role="radio"
              aria-checked={k === chartKey}
              onClick={() => onChange(k)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium ${k === chartKey ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
            >
              {METRICS.find((x) => x.key === k)!.label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-5 grid grid-cols-[minmax(7rem,13rem)_1fr] gap-x-3">
        {values.map((row) => {
          const pct = row.v == null ? 0 : (row.v / axisMax) * 100;
          const isHover = hover === row.name;
          return (
            <div key={row.name} className="contents">
              <div className="flex h-10 items-center text-right text-sm text-slate-700">
                <span className="w-full truncate" title={row.label}>
                  {row.label}
                </span>
              </div>
              <div
                className="relative flex h-10 items-center border-l border-slate-300"
                onMouseEnter={() => setHover(row.name)}
                onMouseLeave={() => setHover(null)}
              >
                {/* gridlines */}
                {ticks.slice(1).map((t) => (
                  <span key={t} aria-hidden className="absolute inset-y-0 w-px bg-slate-100" style={{ left: `${(t / axisMax) * 100}%` }} />
                ))}
                {row.v == null ? (
                  <span className="relative pl-2 text-xs text-slate-400">not measured</span>
                ) : (
                  <>
                    <span
                      className="relative h-5 rounded-r transition-[width] duration-300"
                      style={{ width: `${pct}%`, background: "var(--series-1)", opacity: hover && !isHover ? 0.55 : 1 }}
                    />
                    <span className="relative ml-2 text-xs font-medium tabular-nums text-slate-700">{format(row.v, m.fmt)}</span>
                  </>
                )}
                {isHover && row.v != null && (
                  <div role="tooltip" className="absolute bottom-full left-2 z-10 mb-1 whitespace-nowrap rounded-md bg-slate-900 px-2.5 py-1.5 text-xs text-white shadow-lg">
                    <div className="font-medium">{row.label}</div>
                    <div className="tabular-nums">
                      {m.label}: {format(row.v, m.fmt)}
                      {typeof byName.get(row.name)?.metrics[`${m.key}_n`] === "number" &&
                        ` (n=${byName.get(row.name)!.metrics[`${m.key}_n`]})`}
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
        {/* x axis */}
        <div />
        <div className="relative mt-1 h-4 text-[11px] tabular-nums text-slate-500">
          {ticks.map((t) => (
            <span key={t} className="absolute -translate-x-1/2" style={{ left: `${(t / axisMax) * 100}%` }}>
              {m.fmt === "sec" ? `${t / 1000}s` : m.fmt === "pct" ? `${t * 100}%` : t}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}

function niceTicks(maxMs: number): number[] {
  const step = maxMs <= 4000 ? 1000 : maxMs <= 10000 ? 2000 : 5000;
  const top = Math.ceil(maxMs / step) * step;
  return Array.from({ length: top / step + 1 }, (_, i) => i * step);
}

function MetricTable({ configs, byName }: { configs: typeof CONFIGS; byName: Map<string, EvalRun> }) {
  return (
    <section aria-labelledby="table-title" className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <h2 id="table-title" className="border-b border-slate-200 px-5 py-3 font-medium">
        All metrics
      </h2>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="px-5 py-2 font-medium">Metric</th>
              {configs.map((c) => (
                <th key={c.name} className="px-4 py-2 text-right font-medium">
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {METRICS.map((m) => (
              <tr key={m.key}>
                <th scope="row" className="px-5 py-2 text-left font-normal text-slate-700" title={m.help}>
                  {m.label}
                  <span className="ml-1 text-xs text-slate-400">{m.higherIsBetter ? "↑" : "↓"}</span>
                </th>
                {configs.map((c) => (
                  <td key={c.name} className="px-4 py-2 text-right tabular-nums text-slate-900">
                    {format(num(byName.get(c.name), m.key), m.fmt)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="border-t border-slate-200 px-5 py-2 text-xs text-slate-500">
        RAGAS metrics are measured for the baseline and the shipped config (Groq free-tier quota); “–” means not measured.
      </p>
    </section>
  );
}
