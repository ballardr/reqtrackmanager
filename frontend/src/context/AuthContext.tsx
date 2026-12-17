import { useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { AUTH_UNAUTHORIZED_EVENT, api, ensureMediaToken, loadStoredToken, setAuthToken } from "../api/client";
import type { UiPreferenceValue, User } from "../api/types";
import { applyUiPreferencePatch } from "./uiPreferencePatch";
import { AuthContext, type AuthContextValue, type LoginResult } from "./AuthContextValue";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { clearEditorDrafts } from "../utils/editorDrafts";
import { clearReturnTo, rememberReturnTo } from "../utils/returnTo";

// Login and 2FA verification take their own ceiling: an ordinary read uses the client default (`READ_TIMEOUT_MS`) and a
// write waits indefinitely. Both run `verify_password` (bcrypt cost 12, ~200 ms of CPU), which queues behind concurrent
// logins instead of failing, so without a ceiling the submit button spins with no feedback. 45 s only fires under abnormal
// contention or an outage. See docs/decisions.md, "bcrypt login cost under concurrent load".
const LOGIN_TIMEOUT_MS = 45_000;

/** Provides the authenticated user and login/logout actions to the app. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(() => loadStoredToken() !== null);

  const refreshUser = useCallback(async () => {
    try {
      const me = await api.get<User>("/api/v1/auth/me");
      await ensureMediaToken();
      setUser(me);
    } catch {
      setAuthToken(null);
      setUser(null);
    }
  }, []);

  useLoadOnChange(() => {
    if (!loadStoredToken()) return;
    refreshUser().finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (email: string, password: string): Promise<LoginResult> => {
    const result = await api.post<
      { access_token: string; user: User } | { requires_2fa: true; challenge_token: string }
    >("/api/v1/auth/login", { email, password }, LOGIN_TIMEOUT_MS);
    if ("requires_2fa" in result) {
      return { requires2fa: true, challengeToken: result.challenge_token };
    }
    setAuthToken(result.access_token);
    await ensureMediaToken();
    setUser(result.user);
    return { requires2fa: false, user: result.user };
  }, []);

  const signup = useCallback(
    async (
      email: string, password: string, displayName: string, inviteToken?: string,
      names?: { given_name: string; family_name: string },
    ): Promise<User | null> => {
      const result = await api.post<{ access_token?: string; user?: User; confirmation_required?: boolean }>("/api/v1/auth/signup", {
        email,
        password,
        display_name: displayName,
        given_name: names?.given_name || undefined,
        family_name: names?.family_name || undefined,
        invite_token: inviteToken || undefined,
      });
      if (result.confirmation_required || !result.access_token || !result.user) return null;
      setAuthToken(result.access_token);
      await ensureMediaToken();
      setUser(result.user);
      return result.user;
    },
    [],
  );

  const verify2fa = useCallback(async (challengeToken: string, code: string): Promise<User> => {
    const result = await api.post<{ access_token: string; user: User }>(
      "/api/v1/auth/2fa/verify",
      { challenge_token: challengeToken, code },
      LOGIN_TIMEOUT_MS,
    );
    setAuthToken(result.access_token);
    await ensureMediaToken();
    setUser(result.user);
    return result.user;
  }, []);

  // A deliberate sign-out forgets any remembered page and removes every editor's unsaved draft: the next person to use
  // this browser is not taken to the page and cannot read the work. An expired session keeps both.
  const logout = useCallback(() => {
    clearReturnTo();
    clearEditorDrafts();
    setAuthToken(null);
    setUser(null);
  }, []);

  // `AUTH_UNAUTHORIZED_EVENT` (client.ts) means the session token is dead (expired, or invalidated by a password or 2FA
  // change in another tab). Clearing `user` at once makes `ProtectedRoutes` (App.tsx) redirect to /login instead of
  // leaving the page on stale data until a hard refresh.
  useEffect(() => {
    const onUnauthorized = () => {
      // The page the person was on is where signing in again returns them.
      rememberReturnTo(window.location.pathname + window.location.search + window.location.hash);
      setAuthToken(null);
      setUser(null);
    };
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  // Applied optimistically (an instant toggle should not wait on a round trip) and persisted server-side, so it follows
  // the user across devices. A refused write re-syncs the local copy from the server and rejects, so a caller that
  // reports "saved" can await it and report the failure.
  const setUiPreferences = useCallback(
    async (patch: Record<string, UiPreferenceValue | null>) => {
      setUser((current) => (current ? { ...current, ui_preferences: applyUiPreferencePatch(current.ui_preferences, patch) } : current));
      try {
        await api.patch("/api/v1/auth/me/preferences", { ui_preferences: patch });
      } catch (err) {
        await refreshUser().catch(() => {});
        throw err;
      }
    },
    [refreshUser],
  );

  // Fire-and-forget single-key setter for low-stakes display toggles (view
  // mode, rail collapse): a failed sync is not worth surfacing, the next
  // reload simply shows whatever was last persisted.
  const setUiPreference = useCallback(
    (key: string, value: UiPreferenceValue | null) => {
      setUiPreferences({ [key]: value }).catch(() => {});
    },
    [setUiPreferences],
  );

  return (
    <AuthContext.Provider value={{ user, loading, login, signup, verify2fa, logout, refreshUser, setUiPreference, setUiPreferences }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
