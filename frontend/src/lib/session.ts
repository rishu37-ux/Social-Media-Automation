"use client";

import { useAuth } from "@clerk/nextjs";
import { createContext, useCallback, useContext } from "react";
import { AUTH_MODE, useLocalAuth } from "./auth";
import { DEMO } from "./demo-flag";

export type GetToken = () => Promise<string>;

export interface Workspace {
  id: string;
  name: string;
  role: "owner" | "editor" | "viewer";
}

export interface StudioSession {
  getToken: GetToken;
  workspaceId: string;
  workspace: Workspace;
}

/** Provided by <WorkspaceGate>; holds the workspace the user is acting in. */
export const WorkspaceContext = createContext<{ workspace: Workspace } | null>(null);

/**
 * Clerk session tokens live ~60 s. `getToken()` returns a cached token and
 * refreshes it when needed, so call it per request rather than storing it.
 */
const demoToken: GetToken = async () => "demo";

export function useClerkToken(): GetToken {
  // DEMO and AUTH_MODE are build-time constants, so the hook order is the same on every render.
  if (DEMO) return demoToken;
  if (AUTH_MODE === "local") return useLocalToken();
  return useClerkTokenFromClerk();
}

function useLocalToken(): GetToken {
  const { session } = useLocalAuth();
  const token = session?.token;
  return useCallback(async () => {
    if (!token) throw new Error("Not signed in");
    return token;
  }, [token]);
}

/** Who is signed in, for either sign-in mode: { isLoaded, userId }. */
export function useSignedInUser(): { isLoaded: boolean; userId: string | null | undefined } {
  if (AUTH_MODE === "local") {
    // eslint-disable-next-line react-hooks/rules-of-hooks
    const { ready, session } = useLocalAuth();
    return { isLoaded: ready, userId: session?.email ?? null };
  }
  // eslint-disable-next-line react-hooks/rules-of-hooks
  const { isLoaded, userId } = useAuth();
  return { isLoaded, userId };
}

function useClerkTokenFromClerk(): GetToken {
  const { getToken } = useAuth();
  return useCallback(async () => {
    const token = await getToken();
    if (!token) throw new Error("Not signed in");
    return token;
  }, [getToken]);
}

export function useStudioSession(): StudioSession {
  const getToken = useClerkToken();
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useStudioSession() must be used inside <WorkspaceGate>");
  return { getToken, workspaceId: ctx.workspace.id, workspace: ctx.workspace };
}

const storageKey = (userId: string) => `studio:workspace:${userId}`;

export function readStoredWorkspace(userId: string): string | null {
  try {
    return window.localStorage.getItem(storageKey(userId));
  } catch {
    return null;
  }
}

export function storeWorkspace(userId: string, workspaceId: string): void {
  try {
    window.localStorage.setItem(storageKey(userId), workspaceId);
  } catch {
    /* private mode / blocked storage: selection just isn't remembered */
  }
}
