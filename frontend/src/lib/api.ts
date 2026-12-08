// Typed fetch wrapper. Run `npm run gen:api` to regenerate types from FastAPI's OpenAPI schema.
import { demoApi } from "./demo";
import { type LocalSession, UNAUTHORIZED_EVENT } from "./auth";
import type { GetToken, Workspace } from "./session";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Platform = "youtube" | "instagram" | "facebook";
export type PostFormat = "reel" | "video" | "photo" | "text" | "story" | "carousel";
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
    slides?: { headline: string; body: string }[];
  } | null;
  media_type: "video" | "image" | "carousel" | "none";
  preview_url: string | null;
  /** Carousel slides, in order. */
  preview_urls?: string[];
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
  /** Audience timezone: posts are timed to its local peak hours. */
  timezone?: string;
  /** Earned autopilot: approvals in a row; publishing without review only acts from autopilot_unlock on. */
  approval_streak?: number;
  autopilot_unlock?: number;
  autopilot_active?: boolean;
  /** This page's brain: lessons from your feedback, followed by the Strategist and Creator. */
  lessons?: { id: string; text: string; source: "feedback" | "you"; at: string }[];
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
  timezone?: string;
}

export interface Playbook {
  timezone: string;
  own_hours_local: number[];
  own_posts_analyzed: number;
  own_data_min_posts: number;
  platforms: Record<Platform, {
    matrix: number[][];
    windows: { label: string; days: string; hours: string; weight: number; sources: string[] }[];
    content: string[];
  }>;
  content: string[];
  genres_india: [string, number][];
  sources: Record<string, { title: string; url: string }>;
  reviewed: string;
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

export interface SettingField {
  key: string;
  label: string;
  secret: boolean;
  placeholder: string;
  /** "portal": saved on the Setup page; "server": from the server's .env; "none": not set */
  source: "portal" | "server" | "none";
  /** Secrets: "••••" + last 4 characters. Other settings: the value. */
  preview: string | null;
  /** A fixed choice (dropdown); empty for free text. */
  options?: string[];
}

export interface AIProviderInfo {
  id: string;
  name: string;
  /** The setting holding this provider's key; null when none is needed (Ollama). */
  key_field: string | null;
  default_model: string;
  needs_base_url: boolean;
  /** Short note on free use; "" when there is none. */
  free: string;
  keys_url: string;
}

export interface SettingsGroup {
  group: string;
  title: string;
  fields: SettingField[];
}

export interface SetupStep {
  id: string;
  title: string;
  done: boolean;
  optional: boolean;
  href: string;
}

export interface SetupStatus {
  steps: SetupStep[];
  redirect_urls: { meta: string; google: string };
  /** Where media is kept: this server's disk ("local") or S3/R2; `public` when platforms can reach it. */
  storage?: { backend: "local" | "s3"; public: boolean; public_base_url: string };
  is_admin: boolean;
}

export type Mood = "calm" | "uplifting" | "dramatic" | "mysterious" | "energetic" | "lofi";
export const MOODS: Mood[] = ["calm", "uplifting", "dramatic", "mysterious", "energetic", "lofi"];

export interface MusicTrack {
  id: string;
  title: string;
  artist: string | null;
  mood: Mood;
  duration_s: number;
  source: string;
  source_page: string | null;
  license: string;
  attribution: string | null;
}

export type FunnelStage = "planned" | "created" | "approved" | "scheduled" | "published";

export interface PlatformOverview {
  platform: Platform;
  days: number;
  accounts: { id: string; display_name: string; status: string }[];
  funnel: { stage: FunnelStage; label: string; count: number; rate_from_previous: number | null }[];
  now: { creating: number; review: number; waiting_to_publish: number; rejected: number; failed: number };
  totals: { views: number; likes: number; comments: number; shares: number; published_posts: number };
  formats: Partial<Record<PostFormat, number>>;
  daily: { day: string; views: number }[];
  top_posts: PlatformPost[];
  posts: PlatformPost[];
}

export interface PlatformPost {
  id: string;
  title: string;
  format: PostFormat;
  stage: FunnelStage;
  state: "creating" | "review" | "rejected" | "publishing" | "not_sent" | "failed" | "scheduled" | "published";
  planned_at: string;
  scheduled_for: string | null;
  permalink: string | null;
  error: string | null;
  views: number;
  likes: number;
}

export type Actor = "strategist" | "creator" | "rules" | "renderer" | "reviewer" | "publisher" | "platform" | "system";

export interface ActivityEvent {
  id: string;
  at: string;
  actor: Actor;
  kind: string;
  message: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: Record<string, any>;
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
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (res.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/** Sign-in endpoints (AUTH_MODE=local); they need no token. */
async function open<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  return res.json() as Promise<T>;
}

export const authApi = {
  status: () => open<{ mode: "local" | "clerk"; needs_first_user: boolean }>("/api/auth/status"),
  register: (email: string, password: string, workspace_name: string) =>
    open<LocalSession>("/api/auth/register", { email, password, workspace_name }),
  login: (email: string, password: string) => open<LocalSession>("/api/auth/login", { email, password }),
};

export interface AutopilotSettings {
  enabled: boolean;
  min_queue: number;
  retry_failed: boolean;
  cross_post: boolean;
  insights: { posts_analyzed: number; best_hours_utc: number[]; top_formats: { format: string; avg_views: number; posts: number }[]; updated_at: string } | null;
  last_tick_at: string | null;
}

export interface AgentFeedItem {
  at: string;
  agent: string;
  kind: string;
  message: string;
  item_id?: string | null;
  post?: string | null;
}

export interface AgentsOverview {
  agents: {
    clipper?: { running: number; clips_7d: number };
    autopilot: { enabled: boolean; last_run_at: string | null };
    strategist: { planning: number };
    creator: { writing: number };
    rules: { flagged: number };
    renderer: { rendering: number };
    reviewer: { waiting: number };
    publisher: { queued: number; scheduled: number; failed: number };
    platforms: { published_7d: Partial<Record<Platform, number>> };
    analyst: { insights: AutopilotSettings["insights"] };
    distributor: { cross_posts_7d: number; share_drafts_open: number; shared: number; cross_post_on: boolean };
  };
  feed: AgentFeedItem[];
}

export interface ShareTarget { id: string; name: string; url: string; kind: "group" | "page" | "other"; notes: string | null }

export interface ShareKitPost {
  job_id: string;
  platform: Platform;
  permalink: string;
  format: PostFormat;
  title: string;
  published_at: string | null;
  drafts: { id: string; target_id: string; text: string; shared_at: string | null }[];
}

export type StarterStatus = { state: "idle" | "queued" | "running" | "done" | "failed"; mood?: string; checking?: string; added?: number; skipped?: number; error?: string };

export interface ClipJob {
  id: string;
  brief_id: string;
  run_id: string | null;
  source_url: string | null;
  source_title: string | null;
  uploaded: boolean;
  max_clips: number;
  max_minutes: number;
  status: "queued" | "fetching" | "transcribing" | "picking" | "rendering" | "done" | "failed";
  progress: string | null;
  error: string | null;
  clips: { item_id: string; title: string; start: number; end: number; score: number }[];
  created_at: string;
}

export interface HealthCheck { id: string; label: string; status: "ok" | "warn" | "error"; detail: string; fix: string | null }
export interface Health { status: "ok" | "warn" | "error"; checks: HealthCheck[]; checked_at: string }
export interface CalendarEntry {
  id: string;
  item_id: string;
  title: string;
  format: PostFormat;
  platform: Platform | null;
  at: string;
  status: "awaiting_approval" | "pending" | "queued" | "publishing" | "scheduled" | "published" | "error";
  permalink: string | null;
}
export interface AIUsage { calls: number; tokens: number; limit: number; day: string }
export interface BulkResult { done: string[]; skipped: { item_id: string; reason: string }[] }

export interface TeamMember { id: string; email: string; is_admin: boolean; created_at: string }

const httpApi = (auth: ApiAuth) => ({
  health: () => request<Health>("/api/health", auth),
  calendar: (start: string, days = 7) =>
    request<{ entries: CalendarEntry[] }>(`/api/calendar?start=${encodeURIComponent(start)}&days=${days}`, auth),
  aiUsage: () => request<AIUsage>("/api/ai/usage", auth),
  decideMany: (item_ids: string[], decision: "approved" | "rejected", notes = "") =>
    request<BulkResult>("/api/approvals/bulk", auth, { method: "POST", body: JSON.stringify({ item_ids, decision, notes }) }),
  teamMembers: () => request<TeamMember[]>("/api/auth/users", auth),
  clipJobs: () => request<ClipJob[]>("/api/clips", auth),
  clipLink: (body: { brief_id: string; url: string; max_clips: number; max_minutes: number; rights_confirmed: boolean }) =>
    request<ClipJob>("/api/clips", auth, { method: "POST", body: JSON.stringify(body) }),
  clipUpload: (form: FormData) => request<ClipJob>("/api/clips/upload", auth, { method: "POST", body: form }),
  autopilot: () => request<AutopilotSettings>("/api/autopilot", auth),
  addLesson: (briefId: string, text: string) =>
    request<Brief>(`/api/briefs/${briefId}/lessons`, auth, { method: "POST", body: JSON.stringify({ text }) }),
  deleteLesson: (briefId: string, lessonId: string) =>
    request<Brief>(`/api/briefs/${briefId}/lessons/${lessonId}`, auth, { method: "DELETE" }),
  updateAutopilot: (body: Partial<Pick<AutopilotSettings, "enabled" | "min_queue" | "retry_failed" | "cross_post">>) =>
    request<AutopilotSettings>("/api/autopilot", auth, { method: "PUT", body: JSON.stringify(body) }),
  runAutopilotNow: () => request<{ ok: boolean }>("/api/autopilot/run-now", auth, { method: "POST" }),
  agentsOverview: () => request<AgentsOverview>("/api/agents/overview", auth),
  playbook: (timezone: string) => request<Playbook>(`/api/playbook?timezone=${encodeURIComponent(timezone)}`, auth),
  shareTargets: () => request<ShareTarget[]>("/api/share-targets", auth),
  addShareTarget: (body: { name: string; url: string; kind: string; notes?: string }) =>
    request<ShareTarget>("/api/share-targets", auth, { method: "POST", body: JSON.stringify(body) }),
  deleteShareTarget: (id: string) => request<void>(`/api/share-targets/${id}`, auth, { method: "DELETE" }),
  shareKit: () => request<ShareKitPost[]>("/api/share-kit", auth),
  writeShareDrafts: (jobId: string) => request<{ written: number }>(`/api/share-kit/${jobId}/drafts`, auth, { method: "POST" }),
  editShareDraft: (id: string, text: string) =>
    request<{ ok: boolean }>(`/api/share-kit/drafts/${id}`, auth, { method: "PUT", body: JSON.stringify({ text }) }),
  markShared: (id: string) => request<{ ok: boolean }>(`/api/share-kit/drafts/${id}/shared`, auth, { method: "POST" }),
  musicStarterPack: (per_mood = 2) =>
    request<StarterStatus>("/api/music/starter-pack", auth, { method: "POST", body: JSON.stringify({ per_mood }) }),
  musicStarterStatus: () => request<StarterStatus>("/api/music/starter-pack", auth),
  addTeamMember: (body: { email: string; password: string; workspace_id?: string; role: string }) =>
    request<{ id: string; email: string }>("/api/auth/users", auth, { method: "POST", body: JSON.stringify(body) }),
  changePassword: (current_password: string, new_password: string) =>
    request<{ ok: boolean }>("/api/auth/password", auth, { method: "POST", body: JSON.stringify({ current_password, new_password }) }),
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
  activity: (itemId: string) => request<ActivityEvent[]>(`/api/items/${itemId}/activity`, auth),
  /** `lesson`: what the person typed, for the page brain (not the rules-check text added to `notes`). */
  decide: (id: string, decision: Decision, notes = "", lesson = "") =>
    request<{ ok: boolean }>(`/api/items/${id}/decision`, auth, {
      method: "POST",
      body: JSON.stringify({ decision, notes, lesson }),
    }),
  accounts: () => request<SocialAccount[]>("/api/accounts", auth),
  me: () => request<{ user_id: string; is_admin: boolean }>("/api/me", auth),
  setup: () => request<SetupStatus>("/api/setup", auth),
  settings: () => request<SettingsGroup[]>("/api/settings", auth),
  saveSettings: (values: Record<string, string | null>) =>
    request<SettingsGroup[]>("/api/settings", auth, { method: "PUT", body: JSON.stringify({ values }) }),
  testSettings: (group: string) =>
    request<{ ok: boolean; message: string }>(`/api/settings/test/${group}`, auth, { method: "POST" }),
  aiProviders: () => request<AIProviderInfo[]>("/api/settings/ai/providers", auth),
  aiModels: (provider: string) =>
    request<{ models: string[]; message: string | null }>(`/api/settings/ai/models?provider=${encodeURIComponent(provider)}`, auth),
  music: () => request<MusicTrack[]>("/api/music", auth),
  addMusicFromCommons: (title: string, mood: Mood) =>
    request<MusicTrack>("/api/music/commons", auth, { method: "POST", body: JSON.stringify({ title, mood }) }),
  uploadMusic: (form: FormData) => request<MusicTrack>("/api/music/upload", auth, { method: "POST", body: form }),
  deleteMusic: (id: string) => request<void>(`/api/music/${id}`, auth, { method: "DELETE" }),
  platform: (platform: Platform, days = 30) =>
    request<PlatformOverview>(`/api/platforms/${platform}?days=${days}`, auth),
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
