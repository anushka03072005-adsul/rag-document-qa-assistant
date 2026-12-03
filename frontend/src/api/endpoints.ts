// One typed function per backend route.

import { API_BASE, api, errorFrom, tokens } from "./client";
import type {
  Conversation,
  DocumentItem,
  EvalRun,
  Member,
  Message,
  TokenPair,
  User,
  Workspace,
} from "./types";

export const auth = {
  async login(email: string, password: string): Promise<void> {
    // OAuth2 password flow: form-encoded, the email goes in `username`.
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      body: new URLSearchParams({ username: email, password }),
    });
    if (!res.ok) throw await errorFrom(res);
    tokens.set((await res.json()) as TokenPair);
  },
  register: (email: string, password: string) =>
    api<User>("/auth/register", { method: "POST", json: { email, password } }),
  me: () => api<User>("/auth/me"),
};

export const workspaces = {
  list: () => api<Workspace[]>("/workspaces"),
  get: (id: string) => api<Workspace>(`/workspaces/${id}`),
  create: (name: string) => api<Workspace>("/workspaces", { method: "POST", json: { name } }),
  members: (id: string) => api<Member[]>(`/workspaces/${id}/members`),
  invite: (id: string, email: string) =>
    api<Member>(`/workspaces/${id}/members`, { method: "POST", json: { email } }),
};

export const documents = {
  list: (ws: string) => api<DocumentItem[]>(`/workspaces/${ws}/documents`),
  upload(ws: string, file: File) {
    const body = new FormData();
    body.append("file", file);
    return api<DocumentItem>(`/workspaces/${ws}/documents`, { method: "POST", body });
  },
  remove: (ws: string, id: string) =>
    api<void>(`/workspaces/${ws}/documents/${id}`, { method: "DELETE" }),
};

export const conversations = {
  list: (ws: string) => api<Conversation[]>(`/workspaces/${ws}/conversations`),
  create: (ws: string) =>
    api<Conversation>(`/workspaces/${ws}/conversations`, { method: "POST", json: {} }),
  messages: (ws: string, id: string) =>
    api<Message[]>(`/workspaces/${ws}/conversations/${id}/messages`),
  remove: (ws: string, id: string) =>
    api<void>(`/workspaces/${ws}/conversations/${id}`, { method: "DELETE" }),
};

export const evals = {
  runs: () => api<EvalRun[]>("/eval/runs"),
};
