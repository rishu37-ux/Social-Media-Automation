"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

/**
 * Which sign-in this build uses. "local" (default): the portal's own email + password
 * accounts, nothing outside to set up. "clerk": Clerk (NEXT_PUBLIC_AUTH_MODE=clerk plus
 * the Clerk keys). Build-time constant, so the unused path is dropped from the bundle.
 */
export const AUTH_MODE: "local" | "clerk" = process.env.NEXT_PUBLIC_AUTH_MODE === "clerk" ? "clerk" : "local";

export interface LocalSession {
  token: string;
  expires_at: number; // unix seconds
  email: string;
  is_admin: boolean;
}

const KEY = "studio:session";
export const UNAUTHORIZED_EVENT = "studio:unauthorized";

function read(): LocalSession | null {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? "null") as LocalSession | null;
    return s && s.expires_at * 1000 > Date.now() ? s : null;
  } catch {
    return null;
  }
}

interface LocalAuth {
  ready: boolean;
  session: LocalSession | null;
  signIn: (s: LocalSession) => void;
  signOut: () => void;
}

const Ctx = createContext<LocalAuth | null>(null);

export function LocalAuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [session, setSession] = useState<LocalSession | null>(null);
  useEffect(() => {
    setSession(read());
    setReady(true);
  }, []);
  const signIn = useCallback((s: LocalSession) => {
    try {
      localStorage.setItem(KEY, JSON.stringify(s));
    } catch {
      /* storage blocked: signed in for this tab only */
    }
    setSession(s);
  }, []);
  const signOut = useCallback(() => {
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* nothing stored */
    }
    setSession(null);
  }, []);
  useEffect(() => {
    // The API answered 401: the session expired or the account was removed
    const on = () => signOut();
    window.addEventListener(UNAUTHORIZED_EVENT, on);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, on);
  }, [signOut]);
  const value = useMemo(() => ({ ready, session, signIn, signOut }), [ready, session, signIn, signOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLocalAuth(): LocalAuth {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useLocalAuth() must be used inside <LocalAuthProvider>");
  return ctx;
}
