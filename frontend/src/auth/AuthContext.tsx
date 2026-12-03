import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { tokens } from "../api/client";
import { auth } from "../api/endpoints";
import type { User } from "../api/types";

interface AuthState {
  user: User | null;
  loading: boolean; // true while checking a stored session on page load
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(Boolean(tokens.refresh()));
  const queryClient = useQueryClient();

  // Restore the session from stored tokens (refreshing them if expired).
  useEffect(() => {
    if (!tokens.refresh()) return;
    auth
      .me()
      .then(setUser)
      .catch(() => tokens.clear())
      .finally(() => setLoading(false));
  }, []);

  // If a refresh fails anywhere in the app, tokens are cleared: sign out here too.
  useEffect(
    () =>
      tokens.subscribe((signedIn) => {
        if (!signedIn) {
          setUser(null);
          queryClient.clear(); // never show one user's cached data to the next
        }
      }),
    [queryClient],
  );

  const value: AuthState = {
    user,
    loading,
    async login(email, password) {
      await auth.login(email, password);
      setUser(await auth.me());
    },
    async register(email, password) {
      await auth.register(email, password);
      await auth.login(email, password);
      setUser(await auth.me());
    },
    logout: () => tokens.clear(),
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
