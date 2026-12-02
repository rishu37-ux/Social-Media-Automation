// Typed fetch wrapper. Run `npm run gen:api` to regenerate types from FastAPI's OpenAPI schema.
import { demoApi } from "./demo";
import type { GetToken, Workspace } from "./session";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Platform = "youtube" | "instagram" | "facebook";
export type PostFormat = "reel" | "video" | "photo" | "text" | "story";
/** Every format except reels is published to Facebook only. */
export const FACEBOOK_ONLY_FORMATS: PostFormat[] = ["video", "photo", "text", "story"];
export type Decision = "approved" | "rejected" | "revise";
export type ItemStatus =
  | "drafting" | "rendering" | "awaiting_approval" | "deciding" | "publishing" | "done" | "rejected" | "failed";

export interface RulesIssue {
  code: string;
  severity: "block" | "warn";
  message: string;
  excerpt: string;
}

/** Result of the automatic pre-publish rules check (backend/app/compliance). */
export interface RulesReport {
  ok: boolean;
  issues: RulesIssue[];
}

export interface ApprovalItem {
  id: string;
  format: PostFormat;
  idea: { working_title: string; hook: string; target_platforms: Platform[]; suggested_publish_at: string };
  /** Video scripts have description + scenes; photo/text/story posts have caption + overlay_text. */
  script: {
    title: string;
    description?: string;
    caption?: string;
    overlay_text?: string;
    hashtags: string[];
    scenes?: { voiceover: string }[];
  } | null;
  media_type: "video" | "image" | "none";
  preview_url: string | null;
  compliance: RulesReport | null;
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
  format: PostFormat;
  compliance: RulesReport | null;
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
  formats: PostFormat[];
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
  formats: PostFormat[];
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

export interface Goal {
  id: string;
  metric: "views";
  target: number;
  days: number;
  timezone: string;
  account: { id: string; platform: Platform; display_name: string };
  starts_on: string;
  ends_on: string;
  views: number;
  remaining: number;
  days_elapsed: number;
  days_left: number;
  required_per_day: number;
  target_per_day: number;
  projected: number;
  status: "not_started" | "on_track" | "behind" | "reached" | "missed";
  daily: { day: string; views: number }[];
}

export interface GoalInput {
  social_account_id: string;
  target: number;
  starts_on: string;
  days: number;
  timezone: string;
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
  goals: () => request<Goal[]>("/api/goals", auth),
  createGoal: (goal: GoalInput) => request<Goal>("/api/goals", auth, { method: "POST", body: JSON.stringify(goal) }),
  deleteGoal: (id: string) => request<void>(`/api/goals/${id}`, auth, { method: "DELETE" }),
  connectUrl: (provider: "meta" | "youtube") => request<{ url: string }>(`/api/accounts/${provider}/connect`, auth),
  dailyViews: (days = 30) => request<DailyViews[]>(`/api/analytics/daily?days=${days}`, auth),
});

export type StudioApi = ReturnType<typeof httpApi>;

// Same expression as lib/demo-flag.ts, inlined so production builds drop ./demo.
export const api = (auth: ApiAuth): StudioApi =>
  process.env.NEXT_PUBLIC_DEMO_MODE === "1" && process.env.NODE_ENV !== "production" ? demoApi : httpApi(auth);
