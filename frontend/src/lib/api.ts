// Typed fetch wrapper. Run `npm run gen:api` to regenerate types from FastAPI's OpenAPI schema.
import type { GetToken, Workspace } from "./session";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Platform = "youtube" | "instagram" | "facebook";
export type Decision = "approved" | "rejected" | "revise";

export interface ApprovalItem {
  id: string;
  idea: { working_title: string; hook: string; target_platforms: Platform[]; suggested_publish_at: string };
  script: { title: string; description: string; hashtags: string[]; scenes: { voiceover: string }[] } | null;
  preview_url: string;
}

export interface ApiAuth {
  getToken: GetToken;
  /** Omit only for user-level endpoints (/api/me/*). */
  workspaceId?: string;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, auth: ApiAuth, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${await auth.getToken()}`);
  if (auth.workspaceId) headers.set("X-Workspace-Id", auth.workspaceId);
  if (init.body) headers.set("Content-Type", "application/json");

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = (auth: ApiAuth) => ({
  myWorkspaces: () => request<Workspace[]>("/api/me/workspaces", auth),
  createWorkspace: (name: string) =>
    request<Workspace>("/api/me/workspaces", auth, { method: "POST", body: JSON.stringify({ name }) }),

  approvals: () => request<ApprovalItem[]>("/api/approvals", auth),
  decide: (id: string, decision: Decision, notes = "") =>
    request(`/api/items/${id}/decision`, auth, { method: "POST", body: JSON.stringify({ decision, notes }) }),
  startRun: (briefId: string) => request<{ run_id: string }>(`/api/briefs/${briefId}/runs`, auth, { method: "POST" }),
  connectUrl: (provider: "meta" | "youtube") => request<{ url: string }>(`/api/accounts/${provider}/connect`, auth),
  dailyViews: (days = 30) =>
    request<{ day: string; platform: Platform; views: number }[]>(`/api/analytics/daily?days=${days}`, auth),
});
