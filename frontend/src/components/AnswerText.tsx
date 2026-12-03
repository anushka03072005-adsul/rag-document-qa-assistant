// Renders an answer, turning each "[file.pdf, p. 3]" marker into a clickable
// citation chip. Only citations the server verified (the cited page was really
// among the retrieved chunks) become chips; anything else stays as plain text
// with a warning style, so a made-up citation never looks trustworthy.

import type { ReactNode } from "react";
import type { Citation } from "../api/types";

// Same patterns as backend/app/services/llm.py.
const CITATION_RE = /\[([^[\]]+?)\]/g;
const LABEL_RE = /^\s*(.+?)\s*,\s*p(?:age|\.)?\s*(\d+)\s*$/i;
const BOLD_RE = /\*\*(.+?)\*\*/g;

export function findCitation(label: string, citations: Citation[]): Citation | undefined {
  const m = LABEL_RE.exec(label);
  if (!m) return undefined;
  const file = m[1].toLowerCase();
  const page = Number(m[2]);
  return citations.find((c) => c.filename.toLowerCase() === file && c.page_number === page);
}

export function AnswerText({
  text,
  citations,
  onCite,
}: {
  text: string;
  citations: Citation[];
  onCite: (c: Citation) => void;
}) {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(CITATION_RE)) {
    out.push(...bold(text.slice(last, m.index), out.length));
    const labels = m[1].split(";");
    const parsed = labels.map((l) => ({ label: l.trim(), cite: findCitation(l, citations) }));
    if (parsed.some((p) => LABEL_RE.test(p.label))) {
      parsed.forEach(({ label, cite }, i) =>
        out.push(
          cite ? (
            <button
              key={`c${m.index}-${i}`}
              onClick={() => onCite(cite)}
              title={`${cite.filename}, page ${cite.page_number}`}
              className="mx-0.5 inline-flex items-center rounded-md bg-indigo-50 px-1.5 py-0.5 align-baseline text-xs font-medium text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-100"
            >
              {shortName(cite.filename)} p.{cite.page_number}
            </button>
          ) : (
            <span
              key={`u${m.index}-${i}`}
              title="This citation could not be matched to a retrieved passage"
              className="mx-0.5 rounded bg-amber-50 px-1 text-xs text-amber-800 line-through decoration-amber-400"
            >
              {label}
            </span>
          ),
        ),
      );
    } else {
      out.push(m[0]); // ordinary brackets, not a citation
    }
    last = m.index + m[0].length;
  }
  out.push(...bold(text.slice(last), out.length));
  return <div className="whitespace-pre-wrap break-words leading-relaxed">{out}</div>;
}

function bold(s: string, keyBase: number): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const m of s.matchAll(BOLD_RE)) {
    parts.push(s.slice(last, m.index));
    parts.push(<strong key={`b${keyBase}-${m.index}`}>{m[1]}</strong>);
    last = m.index + m[0].length;
  }
  parts.push(s.slice(last));
  return parts;
}

function shortName(filename: string): string {
  const base = filename.replace(/\.pdf$/i, "");
  return base.length > 18 ? `${base.slice(0, 16)}…` : base;
}
