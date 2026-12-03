// Shapes returned by the DocMind API (see backend/app/schemas).

export type WorkspaceRole = "owner" | "member";
export type DocumentStatus = "queued" | "processing" | "ready" | "failed";
export type RetrievalMode = "vector" | "hybrid" | "hybrid_rerank";

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface User {
  id: string;
  email: string;
  created_at: string;
}

export interface Workspace {
  id: string;
  name: string;
  owner_id: string;
  created_at: string;
  role: WorkspaceRole;
}

export interface Member {
  user_id: string;
  email: string;
  role: WorkspaceRole;
  joined_at: string;
}

export interface DocumentItem {
  id: string;
  workspace_id: string;
  filename: string;
  size_bytes: number;
  status: DocumentStatus;
  error: string | null;
  page_count: number | null;
  chunk_count: number;
  uploaded_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  id: string;
  workspace_id: string;
  title: string;
  created_at: string;
}

export interface Citation {
  document_id: string;
  filename: string;
  page_number: number;
  chunk_id: number;
  snippet: string;
}

export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  citations: Citation[] | null;
  latency_ms: number | null;
  created_at: string;
}

/** A retrieved chunk, sent in the `sources` event before the answer streams. */
export interface Source {
  chunk_id: number;
  document_id: string;
  filename: string;
  page_number: number;
  score: number;
  snippet: string;
}

export interface DonePayload {
  message_id: number;
  citations: Citation[];
  unverified_citations: string[];
  latency_ms: number;
  retrieval_ms: number;
  first_token_ms: number | null;
}

export interface EvalRun {
  id: string;
  name: string;
  config: Record<string, unknown>;
  metrics: Record<string, unknown>;
  created_at: string;
}
