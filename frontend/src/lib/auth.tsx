import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { api, setToken, setUnauthorizedHandler } from "./api";
import { clearSession, loadSession, saveSession } from "./storage";

export type User = { id: number; email: string; name: string; created_at?: string };
export type AuthPayload = { access_token: string; token_type?: string; user: User };

type AuthContextValue = {
  user: User | null;
  token: string | null;
  ready: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (name: string, email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  applyAuth: (payload: AuthPayload) => Promise<void>;
  refreshMe: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setTokenState] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  const resetLocal = useCallback(async () => {
    setToken(null);
    setTokenState(null);
    setUser(null);
    await clearSession();
  }, []);

  const applyAuth = useCallback(async (payload: AuthPayload) => {
    setToken(payload.access_token);
    setTokenState(payload.access_token);
    setUser(payload.user);
    await saveSession({ token: payload.access_token, user: payload.user });
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      void resetLocal();
    });
    return () => setUnauthorizedHandler(null);
  }, [resetLocal]);

  useEffect(() => {
    let alive = true;
    (async () => {
      const stored = await loadSession();
      if (!alive) return;
      if (stored?.token) {
        setToken(stored.token);
        setTokenState(stored.token);
        setUser(stored.user || null);
        try {
          const me = await api.get<{ user: User }>("/api/auth/me");
          if (!alive) return;
          setUser(me.user);
          await saveSession({ token: stored.token, user: me.user });
        } catch {
          // A 401 triggers resetLocal through the unauthorized handler.
        }
      }
      if (alive) setReady(true);
    })();
    return () => {
      alive = false;
    };
  }, []);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const payload = await api.post<AuthPayload>("/api/auth/login", { email: email.trim(), password }, { auth: false });
      await applyAuth(payload);
    },
    [applyAuth],
  );

  const signUp = useCallback(
    async (name: string, email: string, password: string) => {
      const payload = await api.post<AuthPayload>("/api/auth/register", { name: name.trim(), email: email.trim(), password }, { auth: false });
      await applyAuth(payload);
    },
    [applyAuth],
  );

  const signOut = useCallback(async () => {
    try {
      await api.post("/api/auth/logout", {});
    } catch {
      // Logging out locally is what matters to the user.
    }
    await resetLocal();
  }, [resetLocal]);

  const refreshMe = useCallback(async () => {
    const me = await api.get<{ user: User }>("/api/auth/me");
    setUser(me.user);
    if (token) await saveSession({ token, user: me.user });
  }, [token]);

  const value = useMemo<AuthContextValue>(
    () => ({ user, token, ready, signIn, signUp, signOut, applyAuth, refreshMe }),
    [user, token, ready, signIn, signUp, signOut, applyAuth, refreshMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
