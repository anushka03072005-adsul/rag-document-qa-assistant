// Fetch wrapper: adds the access token, refreshes it once on 401, and turns
// error responses into ApiError with the server's `detail` message.

import type { TokenPair } from "./types";

export const API_BASE = "/api"; // proxied to the backend by Vite (dev) and nginx (Docker)

const ACCESS_KEY = "docmind.access";
const REFRESH_KEY = "docmind.refresh";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

// --- token storage -------------------------------------------------------
// Tokens live in localStorage so a page reload keeps you signed in. Trade-off:
// readable by any script on the page (XSS), unlike an httpOnly cookie. The access
// token is short-lived (15 min) to limit that exposure.

type Listener = (signedIn: boolean) => void;
const listeners = new Set<Listener>();

export const tokens = {
  access: () => localStorage.getItem(ACCESS_KEY),
  refresh: () => localStorage.getItem(REFRESH_KEY),
  set(pair: TokenPair) {
    localStorage.setItem(ACCESS_KEY, pair.access_token);
    localStorage.setItem(REFRESH_KEY, pair.refresh_token);
    listeners.forEach((l) => l(true));
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
    listeners.forEach((l) => l(false));
  },
  subscribe(l: Listener) {
    listeners.add(l);
    return () => {
      listeners.delete(l);
    };
  },
};

// --- refresh -------------------------------------------------------------
// Several requests can fail with 401 at once; they share one refresh call.
let refreshing: Promise<boolean> | null = null;

async function refreshTokens(): Promise<boolean> {
  const refresh = tokens.refresh();
  if (!refresh) return false;
  refreshing ??= (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh }),
      });
      if (!res.ok) return false;
      tokens.set((await res.json()) as TokenPair);
      return true;
    } catch {
      return false;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

/** fetch() with auth + one transparent refresh. Signs out if refresh fails. */
export async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const send = () => {
    const headers = new Headers(init.headers);
    const access = tokens.access();
    if (access) headers.set("Authorization", `Bearer ${access}`);
    return fetch(`${API_BASE}${path}`, { ...init, headers });
  };
  let res = await send();
  if (res.status === 401 && tokens.refresh()) {
    if (await refreshTokens()) {
      res = await send();
    } else {
      tokens.clear(); // session is over: the router sends the user to /login
    }
  }
  return res;
}

export async function errorFrom(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`;
  try {
    const body = await res.json();
    if (typeof body.detail === "string") message = body.detail;
    else if (Array.isArray(body.detail) && body.detail[0]?.msg) message = body.detail[0].msg;
  } catch {
    /* not JSON */
  }
  return new ApiError(res.status, message);
}

/** JSON request helper. */
export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = init;
  const headers = new Headers(rest.headers);
  if (json !== undefined) headers.set("Content-Type", "application/json");
  const res = await authFetch(path, {
    ...rest,
    headers,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (!res.ok) throw await errorFrom(res);
  return (res.status === 204 ? undefined : await res.json()) as T;
}
