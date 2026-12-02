// Typed fetch wrapper. Run `npm run gen:api` to regenerate types from FastAPI's OpenAPI schema.
import { demoApi } from "./demo";
import type { GetToken, Workspace } from "./session";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Platform = "youtube" | "instagram" | "facebook";
export type Decision = "approved" | "rejected" | "revise";
export type ItemStatus =
  | "drafting" | "rendering" | "awaiting_approval" | "deciding" | "publishing" | "done" | "rejected" | "failed";

export interface ApprovalItem {
  id: string;
  idea: { working_title: string; hook: string; target_platforms: Platform[]; suggested_publish_at: string };
  script: { title: string; description: string; hashtags: string[]; scenes: { voiceover: string }[] } | null;
  preview_url: string;
}

export interface PublishStatus {
  platform: Platform;
  status: "pending" | "queued" | "scheduled" | "published" | "error";
  permalink: string | null;
  scheduled_for: string | null;
  error: string | null;
}

export interface RunItem {
  id: string;
  title: string;
  hook: string | null;
  platforms: Platform[];
  publish_at: string | null;
  status: ItemStatus;
  publish: PublishStatus[];
}

export interface AgentRun {
  id: string;
  status: "planning" | "producing";
  created_at: string;
  niche: string | null;
  strategy_notes: string | null;
  items: RunItem[];
}

export interface Brief {
  id: string;
  niche: string;
  audience: string | null;
  tone: string | null;
  language: string;
  platforms: Platform[];
  videos_per_run: number;
  banned_topics: string[];
  style_guide: string;
  account_ids: string[];
  auto_publish: boolean;
}

export interface BriefInput {
  niche: string;
  audience: string;
  tone: string;
  language: string;
  videos_per_run: number;
  style_guide: string;
  banned_topics: string[];
  account_ids: string[];
  auto_publish: boolean;
}

export interface SocialAccount {
  id: string;
  platform: Platform;
  display_name: string;
  status: "active" | "reauth_required";
}

export interface DailyViews {
  day: string;
  platform: Platform;
  views: number;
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

/** FastAPI errors: {detail: "text"} or, for validation, {detail: [{loc, msg}, ...]}. */
async function errorMessage(res: Response): Promise<string> {
  const text = await res.text();
  try {
    const { detail } = JSON.parse(text);
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length)
      return detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.at(-1) ?? "request"}: ${d.msg}`).join("; ");
  } catch {
    /* not JSON */
  }
  return `${res.status} ${text || res.statusText}`;
}

async function request<T>(path: string, auth: ApiAuth, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${await auth.getToken()}`);
  if (auth.workspaceId) headers.set("X-Workspace-Id", auth.workspaceId);
  if (init.body) headers.set("Content-Type", "application/json");

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const httpApi = (auth: ApiAuth) => ({
  myWorkspaces: () => request<Workspace[]>("/api/me/workspaces", auth),
  createWorkspace: (name: string) =>
    request<Workspace>("/api/me/workspaces", auth, { method: "POST", body: JSON.stringify({ name }) }),

  runs: () => request<AgentRun[]>("/api/runs", auth),
  briefs: () => request<Brief[]>("/api/briefs", auth),
  createBrief: (brief: BriefInput) =>
    request<Brief>("/api/briefs", auth, { method: "POST", body: JSON.stringify(brief) }),
  updateBrief: (id: string, brief: BriefInput) =>
    request<Brief>(`/api/briefs/${id}`, auth, { method: "PUT", body: JSON.stringify(brief) }),
  /** Hides the brief and stops new runs; its past runs and analytics are kept. */
  deleteBrief: (id: string) => request<void>(`/api/briefs/${id}`, auth, { method: "DELETE" }),
  startRun: (briefId: string) => request<{ run_id: string }>(`/api/briefs/${briefId}/runs`, auth, { method: "POST" }),
  approvals: () => request<ApprovalItem[]>("/api/approvals", auth),
  decide: (id: string, decision: Decision, notes = "") =>
    request<{ ok: boolean }>(`/api/items/${id}/decision`, auth, {
      method: "POST",
      body: JSON.stringify({ decision, notes }),
    }),
  accounts: () => request<SocialAccount[]>("/api/accounts", auth),
  connectUrl: (provider: "meta" | "youtube") => request<{ url: string }>(`/api/accounts/${provider}/connect`, auth),
  dailyViews: (days = 30) => request<DailyViews[]>(`/api/analytics/daily?days=${days}`, auth),
});

export type StudioApi = ReturnType<typeof httpApi>;

// Same expression as lib/demo-flag.ts, inlined so production builds drop ./demo.
export const api = (auth: ApiAuth): StudioApi =>
  process.env.NEXT_PUBLIC_DEMO_MODE === "1" && process.env.NODE_ENV !== "production" ? demoApi : httpApi(auth);
