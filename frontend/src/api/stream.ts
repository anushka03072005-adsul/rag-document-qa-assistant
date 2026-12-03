// Server-Sent Events over a POST request.
//
// The browser's EventSource only supports GET and cannot send an Authorization
// header, so we POST with fetch and parse the `text/event-stream` body ourselves:
// events are separated by a blank line; each has `event:` and `data:` lines.

import { authFetch, errorFrom } from "./client";
import type { DonePayload, RetrievalMode, Source } from "./types";

export interface StreamHandlers {
  onQuery?: (q: { standalone_question: string; rewritten: boolean }) => void;
  onSources?: (sources: Source[]) => void;
  onToken: (text: string) => void;
  onDone: (done: DonePayload) => void;
  onError: (message: string) => void;
}

export async function streamAnswer(
  workspaceId: string,
  conversationId: string,
  content: string,
  handlers: StreamHandlers,
  options: { mode?: RetrievalMode; signal?: AbortSignal } = {},
): Promise<void> {
  const res = await authFetch(`/workspaces/${workspaceId}/conversations/${conversationId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ content, mode: options.mode }),
    signal: options.signal,
  });
  if (!res.ok || !res.body) {
    handlers.onError((await errorFrom(res)).message);
    return;
  }

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value.replace(/\r\n/g, "\n");
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) >= 0) {
      dispatch(buffer.slice(0, sep), handlers);
      buffer = buffer.slice(sep + 2);
    }
  }
  if (buffer.trim()) dispatch(buffer, handlers);
}

function dispatch(block: string, h: StreamHandlers): void {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  if (!data.length) return; // comment / keep-alive
  const payload = JSON.parse(data.join("\n"));
  switch (event) {
    case "query":
      h.onQuery?.(payload);
      break;
    case "sources":
      h.onSources?.(payload);
      break;
    case "token":
      h.onToken(payload.text);
      break;
    case "done":
      h.onDone(payload);
      break;
    case "error":
      h.onError(payload.detail ?? "Something went wrong.");
      break;
  }
}
