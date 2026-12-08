// In-memory sample data for `npm run demo`. Nothing here talks to a server;
// state resets on page reload. Statuses follow the real item graph:
// drafting (Creator) -> rendering -> awaiting_approval -> publishing -> done.
import type {
  BulkResult,
  CalendarEntry,
  HealthCheck,
  ActivityEvent,
  Actor,
  AgentRun,
  ApprovalItem,
  Brief,
  BriefInput,
  DailyViews,
  Decision,
  Goal,
  GoalInput,
  ItemStatus,
  Mood,
  MusicTrack,
  Platform,
  PlatformOverview,
  PlatformPost,
  PostFormat,
  PublishStatus,
  RulesReport,
  RunItem,
  SettingsGroup,
  AIProviderInfo,
  AgentFeedItem,
  ClipJob,
  Playbook,
  AutopilotSettings,
  ShareTarget,
  StarterStatus,
  SetupStatus,
  SocialAccount,
  StudioApi,
} from "./api";
import { FACEBOOK_ONLY_FORMATS } from "./api";
import playbookDemo from "./playbook-demo.json"; // backend agents/playbook.payload("Asia/Kolkata"), for the preview
import type { Workspace } from "./session";

export const DEMO_WORKSPACE: Workspace = { id: "demo-ws", name: "Cosmos Shorts (demo)", role: "owner" };

const ALL: Platform[] = ["youtube", "instagram", "facebook"];
const SEC = 1000;
const HOUR = 3600 * SEC;
const DAY = 24 * HOUR;

interface DemoItem {
  id: string;
  format: PostFormat;
  title: string;
  hook: string;
  /** Photo/story: text drawn on the image. Text posts: the post itself (in caption). */
  overlay?: string;
  caption?: string;
  compliance?: RulesReport;
  /** Activity log entries, revealed once their time has passed. */
  log?: { at: number; actor: Actor; kind: string; data: Record<string, unknown> }[];
  platforms: Platform[];
  publishAt: number;
  /** [time, status] pairs; the current status is the last one whose time has passed. */
  timeline: [number, ItemStatus][];
  publish: PublishStatus[];
  publishFrom?: number;
}

interface DemoRun {
  id: string;
  createdAt: number;
  niche: string;
  strategyNotes: string;
  plannedAt: number;
  items: DemoItem[];
}

// Everything is built lazily on first use: no module-level side effects, so
// production bundles (where DEMO is false) can drop this file entirely.
let t0 = 0;
let seq = 0;
const nextId = (p: string) => `${p}-${++seq}`;

const job = (platform: Platform, status: PublishStatus["status"], at: number, error: string | null = null,
  format: PostFormat = "reel"): PublishStatus => ({
  platform,
  status,
  scheduled_for: new Date(at).toISOString(),
  permalink:
    status === "published" || status === "scheduled"
      ? platform === "youtube"
        ? "https://youtube.com/shorts/demo"
        : platform === "instagram"
          ? "https://instagram.com/reel/demo"
          : format === "reel" ? "https://facebook.com/reel/demo" : "https://facebook.com/demo"
      : null,
  error,
});

const IDEAS = [
  ["A day on Venus is longer than its year", "Venus spins so slowly that its sunrise takes longer than its orbit."],
  ["Why Saturn could float in a bathtub", "Saturn is less dense than water. You'd need a very big bath."],
  ["The sound of a black hole", "NASA turned pressure waves from Perseus into sound. It's unsettling."],
  ["Footprints on the Moon last millions of years", "No wind, no rain: Apollo bootprints are still there."],
  ["There's a planet made of diamond", "55 Cancri e may be one-third carbon, much of it diamond."],
  ["How cold is space, really?", "It's 2.7 kelvin out there, but you'd still overheat in sunlight."],
  ["Olympus Mons: 2.5 Everests tall", "The biggest volcano in the solar system is on Mars."],
  ["You're made of star stuff", "Every iron atom in your blood was forged in a dying star."],
];

const STRATEGY =
  "Fact-reveal hooks under 2 s keep 71% average view percentage, so keep that format. " +
  "Retire list videos (38% AVP). Post at 15:00 and 19:00 UTC, when most of the audience is active.";

const FB: Platform[] = ["facebook"];

function ev(item: DemoItem, at: number, actor: Actor, kind: string, data: Record<string, unknown> = {}) {
  (item.log ??= []).push({ at, actor, kind, data });
}

const WHY = "Fact-reveal hooks keep 71% average view percentage on this channel; this topic fits that format.";

/** History for seeded posts, ending in their current state. */
function seedLog(item: DemoItem, start: number) {
  const s = (k: number) => start + k * 40 * SEC;
  ev(item, s(0), "strategist", "planned", { format: item.format, platforms: item.platforms, why_now: WHY });
  const blocked = item.compliance && !item.compliance.ok;
  const drafts = blocked ? 3 : 1;
  let k = 1;
  for (let n = 1; n <= drafts; n++) {
    ev(item, s(k++), "creator", "drafted", { draft: n, title: item.title });
    if (blocked) {
      ev(item, s(k++), "rules", "rules_blocked", { issues: item.compliance!.issues.map((i) => ({ code: i.code, excerpt: i.excerpt })) });
      if (n < drafts) ev(item, s(k++), "rules", "sent_back", { attempt: n, max: 2 });
    } else {
      ev(item, s(k++), "rules", "rules_passed");
    }
  }
  const media = item.format === "text" ? "none" : item.format === "photo" || item.format === "story" ? "image" : "video";
  ev(item, s(k++), "renderer", "rendered", { media_type: media, duration_s: 48, music: null });
  ev(item, s(k++), "system", "review_requested", { blocked: !!blocked });
  const status = item.timeline[item.timeline.length - 1][1];
  if (status === "done" || status === "failed") {
    ev(item, s(k++), "reviewer", "decision", { decision: "approved", notes: "" });
    ev(item, s(k++), "publisher", "publish_planned", {
      posts: item.platforms.map((p) => ({ platform: p, publish_at: new Date(item.publishAt).toISOString() })) });
    for (const pub of item.publish) {
      const kind = pub.status === "error" ? "publish_failed" : pub.status;
      ev(item, s(k), "platform", kind, { platform: pub.platform, permalink: pub.permalink, error: pub.error,
        publish_at: pub.scheduled_for });
    }
  }
}
const CLEAN: RulesReport = { ok: true, issues: [] };
const BAIT: RulesReport = {
  ok: false,
  issues: [{
    code: "engagement_bait_comment", severity: "block",
    message: "Engagement bait (comment baiting): Facebook reduces reach and blocks monetization for posts that ask " +
      "people to comment a set word, number or emoji. Ask a genuine question instead.",
    excerpt: "Comment YES if",
  }],
};

function seedRuns(): DemoRun[] {
  t0 = Date.now();
  const yesterday = t0 - 20 * HOUR;
  const item = (format: PostFormat, idea: string[], platforms: Platform[], publishAt: number,
    status: ItemStatus, publish: PublishStatus[] = [], extra: Partial<DemoItem> = {}): DemoItem => ({
    id: nextId("item"), format, title: idea[0], hook: idea[1], platforms, publishAt,
    timeline: [[yesterday, status]], publish, ...extra,
  });
  const itemsY: DemoItem[] = [
    item("reel", IDEAS[0], ALL, t0 - 6 * HOUR, "done",
      ALL.map((p) => job(p, "published", t0 - 6 * HOUR))),
    item("photo", IDEAS[1], FB, t0 - 3 * HOUR, "done", [job("facebook", "published", t0 - 3 * HOUR, null, "photo")],
      { overlay: "Saturn would float in your bathtub" }),
    item("video", ["How big is the universe, really?", "From your street to the cosmic web in six steps."], FB,
      t0 + 26 * HOUR, "done", [job("facebook", "scheduled", t0 + 26 * HOUR, null, "video")]),
    item("text", ["If you could visit one planet…", "Which planet would you visit first, and what would you pack?"], FB,
      t0 + 1 * DAY, "awaiting_approval", [], {
        caption: "Mars has the tallest volcano we know of. Venus rains sulphuric acid. Saturn's moon Titan has " +
          "lakes of methane. If you could spend one day on any world in the solar system, which would you " +
          "choose, and what's the first thing you'd look at?",
      }),
    item("story", IDEAS[1], FB, t0 + 4 * HOUR, "awaiting_approval", [], { overlay: "शनि पानी पर तैर सकता है" }),
    item("reel", [IDEAS[2][0], "Comment YES if you knew NASA turned a black hole into sound!"], ALL, t0 + 1 * DAY,
      "awaiting_approval", [], { compliance: BAIT }),
    item("reel", IDEAS[4], ALL, t0 - 2 * HOUR, "failed", [job("youtube", "published", t0 - 2 * HOUR),
      job("facebook", "published", t0 - 2 * HOUR),
      job("instagram", "error", t0 - 2 * HOUR, "Instagram API error 429: content_publishing_limit reached")]),
  ];
  const older = t0 - 3 * DAY;
  const itemsO: DemoItem[] = [IDEAS[5], IDEAS[6]].map(([title, hook], i) => ({
    id: nextId("item"), format: "reel", title, hook, platforms: ALL, publishAt: older + (i + 1) * DAY,
    timeline: [[older, "done"]],
    publish: ALL.map((p) => job(p, "published", older + (i + 1) * DAY)),
  }));
  itemsY.forEach((i) => seedLog(i, yesterday));
  itemsO.forEach((i) => seedLog(i, older));
  return [
    { id: nextId("run"), createdAt: yesterday, niche: "Space & astronomy facts", strategyNotes: STRATEGY, plannedAt: yesterday, items: itemsY },
    { id: nextId("run"), createdAt: older, niche: "Space & astronomy facts",
      strategyNotes: "No analytics yet: trying three formats (fact reveal, myth vs fact, scale comparison).",
      plannedAt: older, items: itemsO },
  ];
}

const DEMO_ACCOUNTS: SocialAccount[] = [
  { id: "a1", platform: "youtube", display_name: "Cosmos Shorts", status: "active" },
  { id: "a2", platform: "instagram", display_name: "@cosmos.shorts", status: "active" },
  { id: "a3", platform: "facebook", display_name: "Cosmos Shorts Page", status: "active" },
];

let briefs: Brief[] | null = null;
const getBriefs = (): Brief[] =>
  (briefs ??= [{
    id: "demo-brief", niche: "Space & astronomy facts", audience: "Curious 18-34s who like quick science",
    tone: "Awed but precise; no clickbait", language: "en", platforms: ["facebook", "instagram", "youtube"],
    videos_per_run: 12, banned_topics: ["astrology", "UFO conspiracies"], account_ids: ["a1", "a2", "a3"],
    formats: ["reel", "video", "photo", "text", "story"],
    style_guide: "Open on the fact itself. Metric units, with imperial in brackets.",
    auto_publish: true, timezone: "Asia/Kolkata", approval_streak: 7, autopilot_unlock: 10, autopilot_active: false,
    lessons: [
      { id: "l1", text: "Start with the number or the surprising fact, never with 'Did you know'", source: "feedback", at: "2026-11-30T10:00:00Z" },
      { id: "l2", text: "Hindi captions should use simple words, not Sanskrit-heavy Hindi", source: "you", at: "2026-12-01T10:00:00Z" },
    ],
  }]);

/** Mirrors the API's checks in app/api/routes/briefs.py. */
function toBrief(id: string, input: BriefInput): Brief {
  const accounts = DEMO_ACCOUNTS.filter((a) => input.account_ids.includes(a.id));
  const platforms = accounts.map((a) => a.platform);
  if (!accounts.length) throw new Error("account_ids: pick at least one account");
  if (new Set(platforms).size !== platforms.length)
    throw new Error("Pick at most one account per platform; the Publisher posts to one account each.");
  const fbOnly = input.formats.filter((f) => FACEBOOK_ONLY_FORMATS.includes(f));
  if (fbOnly.length && !platforms.includes("facebook"))
    throw new Error(`${fbOnly.join(", ")} posts publish to Facebook: select a Facebook Page.`);
  return {
    id, niche: input.niche.trim(), audience: input.audience.trim(), tone: input.tone.trim(),
    language: input.language, platforms: [...platforms].sort(), videos_per_run: input.videos_per_run,
    banned_topics: input.banned_topics, style_guide: input.style_guide.trim(),
    account_ids: accounts.map((a) => a.id), auto_publish: input.auto_publish, formats: input.formats,
    timezone: input.timezone ?? "Asia/Kolkata", approval_streak: 0, autopilot_unlock: 10, autopilot_active: false, lessons: [],
  };
}

/** Same maths as goals.progress() in backend/app/api/routes/goals.py. */
function goalProgress(g: Omit<Goal, keyof GoalStats>, daily: Map<string, number>, today: string): Goal {
  const dayMs = DAY;
  const start = Date.parse(g.starts_on);
  const end = start + (g.days - 1) * dayMs;
  const todayMs = Date.parse(today);
  const series: { day: string; views: number }[] = [];
  for (let d = start; d <= Math.min(todayMs, end); d += dayMs) {
    const day = new Date(d).toISOString().slice(0, 10);
    series.push({ day, views: daily.get(day) ?? 0 });
  }
  const views = series.reduce((n, p) => n + p.views, 0);
  const elapsed = Math.max(0, Math.min(g.days, Math.round((todayMs - start) / dayMs) + 1));
  const daysLeft = todayMs >= start ? Math.max(0, Math.round((end - todayMs) / dayMs) + 1) : g.days;
  const remaining = Math.max(0, g.target - views);
  const status: Goal["status"] = views >= g.target ? "reached" : todayMs < start ? "not_started"
    : todayMs > end ? "missed" : (views / Math.max(elapsed, 1)) * g.days >= g.target ? "on_track" : "behind";
  return {
    ...g, ends_on: new Date(end).toISOString().slice(0, 10), views, remaining, days_elapsed: elapsed,
    days_left: daysLeft, required_per_day: daysLeft && remaining ? Math.ceil(remaining / daysLeft) : 0,
    target_per_day: Math.ceil(g.target / g.days), projected: elapsed ? Math.round((views / elapsed) * g.days) : 0,
    status, daily: series,
  };
}

type GoalStats = Pick<Goal, "ends_on" | "views" | "remaining" | "days_elapsed" | "days_left" | "required_per_day"
  | "target_per_day" | "projected" | "status" | "daily">;
interface DemoGoal { goal: Omit<Goal, keyof GoalStats>; daily: Map<string, number> }

const isoDay = (ms: number) => new Date(ms).toISOString().slice(0, 10);
let goals: DemoGoal[] | null = null;
const getGoals = (): DemoGoal[] => {
  if (goals) return goals;
  getRuns(); // fixes t0
  const startMs = t0 - 11 * DAY;
  const daily = new Map<string, number>();
  for (let d = 0; d < 12; d++) {
    // ramps from ~18k to ~41k a day; today is a partial day
    const base = 18_000 + d * 2_100 + Math.round(4_000 * Math.sin(d * 1.7));
    daily.set(isoDay(startMs + d * DAY), d === 11 ? Math.round(base * 0.55) : base);
  }
  goals = [{
    goal: { id: "demo-goal", metric: "views", target: 1_000_000, days: 30, timezone: "Asia/Kolkata",
      account: { id: "a3", platform: "facebook", display_name: "Cosmos Shorts Page" }, starts_on: isoDay(startMs) },
    daily,
  }];
  return goals;
};

// ---- Setup page and music library (mirror backend/app/core/integrations.py and api/routes/music.py) ----

type DemoField = [key: string, label: string, secret: boolean, placeholder?: string, options?: string[]];
const AI_IDS = ["anthropic", "openai", "gemini", "groq", "openrouter", "deepseek", "mistral", "ollama", "custom"];
const SETTING_GROUPS: [string, string, DemoField[]][] = [
  ["ai", "AI model (the agents)", [
    ["ai_provider", "Provider", false, "anthropic", AI_IDS], ["ai_model", "Model", false, "Blank: the provider's default"],
    ["ai_base_url", "Base URL (Ollama or custom)", false, "https://…/v1"],
    ["anthropic_api_key", "Claude (Anthropic) key", true, "sk-ant-…"], ["openai_api_key", "OpenAI key", true, "sk-…"],
    ["gemini_api_key", "Gemini key", true, "AIza…"], ["groq_api_key", "Groq key", true, "gsk_…"],
    ["openrouter_api_key", "OpenRouter key", true, "sk-or-…"], ["deepseek_api_key", "DeepSeek key", true, "sk-…"],
    ["mistral_api_key", "Mistral key", true], ["custom_ai_api_key", "Custom API key", true],
    ["ai_daily_call_limit", "Daily AI call limit", false, "Blank: no limit"]]],
  ["voice", "Voice (voiceover for videos)", [
    ["voice_provider", "Voice", false, "auto", ["auto", "edge", "piper", "elevenlabs", "openai"]],
    ["voice_name", "Voice name", false, "Blank: a default voice for the post's language"],
    ["elevenlabs_api_key", "ElevenLabs key", true], ["elevenlabs_default_voice_id", "ElevenLabs voice ID", false]]],
  ["storage", "Media storage (S3 or Cloudflare R2)", [
    ["s3_bucket", "Bucket name", false, "social-studio-media"], ["s3_region", "Region", false, "us-east-1 (R2: auto)"],
    ["s3_endpoint_url", "Endpoint URL", false, "Blank for AWS; R2: https://<account>.r2.cloudflarestorage.com"],
    ["aws_access_key_id", "Access key ID", true], ["aws_secret_access_key", "Secret access key", true]]],
  ["pexels", "Pexels (free stock photos and video)", [["pexels_api_key", "API key", true]]],
  ["pixabay", "Pixabay (free stock photos and video)", [["pixabay_api_key", "API key", true]]],
  ["meta", "Meta app (Facebook and Instagram)", [["meta_app_id", "App ID", false], ["meta_app_secret", "App secret", true]]],
  ["google", "Google (YouTube)", [
    ["google_client_id", "OAuth client ID", false, "….apps.googleusercontent.com"], ["google_client_secret", "OAuth client secret", true]]],
  ["alerts", "Alerts on your phone (Telegram, free)", [
    ["telegram_bot_token", "Telegram bot token", true, "123456:ABC… from @BotFather"],
    ["telegram_chat_id", "Your chat id", false, "From @userinfobot, e.g. 123456789"],
    ["alert_digest_time", "Daily summary at", false, "09:00 (blank: off)"],
    ["alert_timezone", "Time zone", false, "Asia/Kolkata"]]],
];
export const DEMO_AI_PROVIDERS: AIProviderInfo[] = [
  { id: "anthropic", name: "Claude (Anthropic)", key_field: "anthropic_api_key", default_model: "claude-opus-5-5", needs_base_url: false, free: "", keys_url: "https://console.anthropic.com/settings/keys" },
  { id: "openai", name: "ChatGPT (OpenAI)", key_field: "openai_api_key", default_model: "gpt-4.1", needs_base_url: false, free: "", keys_url: "https://platform.openai.com/api-keys" },
  { id: "gemini", name: "Gemini (Google)", key_field: "gemini_api_key", default_model: "gemini-2.5-flash", needs_base_url: false, free: "Free tier with daily limits", keys_url: "https://aistudio.google.com/apikey" },
  { id: "groq", name: "Groq (Llama, Qwen and more)", key_field: "groq_api_key", default_model: "llama-3.3-70b-versatile", needs_base_url: false, free: "Free tier with rate limits", keys_url: "https://console.groq.com/keys" },
  { id: "openrouter", name: "OpenRouter (hundreds of models)", key_field: "openrouter_api_key", default_model: "openrouter/auto", needs_base_url: false, free: "Models ending in :free cost nothing", keys_url: "https://openrouter.ai/settings/keys" },
  { id: "deepseek", name: "DeepSeek", key_field: "deepseek_api_key", default_model: "deepseek-chat", needs_base_url: false, free: "", keys_url: "https://platform.deepseek.com/api_keys" },
  { id: "mistral", name: "Mistral", key_field: "mistral_api_key", default_model: "mistral-large-latest", needs_base_url: false, free: "Free experiment plan", keys_url: "https://console.mistral.ai/api-keys" },
  { id: "ollama", name: "Ollama (free, runs on your own server)", key_field: null, default_model: "llama3.1", needs_base_url: true, free: "Completely free; runs on your hardware", keys_url: "https://ollama.com/download" },
  { id: "custom", name: "Any other OpenAI-compatible API", key_field: "custom_ai_api_key", default_model: "", needs_base_url: true, free: "", keys_url: "" },
];
const DEMO_MODELS: Record<string, string[]> = {
  anthropic: ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
  openai: ["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "gpt-4o-mini"],
  gemini: ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.5-flash-lite"],
  groq: ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen/qwen3-32b"],
  openrouter: ["openrouter/auto", "meta-llama/llama-3.3-70b-instruct:free", "google/gemini-2.5-flash", "openai/gpt-4.1"],
  deepseek: ["deepseek-chat", "deepseek-reasoner"],
  mistral: ["mistral-large-latest", "mistral-small-latest"],
  ollama: ["llama3.1", "qwen2.5:14b", "gemma3:12b"],
  custom: [],
};
const demoSettings = new Map<string, [string, "portal" | "server"]>([
  ["anthropic_api_key", ["sk-ant-demo-7f3a", "portal"]], ["s3_bucket", ["cosmos-shorts-media", "portal"]],
  ["s3_region", ["auto", "portal"]], ["s3_endpoint_url", ["https://demo.r2.cloudflarestorage.com", "portal"]],
  ["aws_access_key_id", ["AKIADEMO9Q2K", "portal"]], ["aws_secret_access_key", ["demo-secret-x81c", "portal"]],
  ["pexels_api_key", ["pexels-demo-55d1", "server"]], ["meta_app_id", ["1234567890123", "portal"]],
  ["meta_app_secret", ["meta-demo-secret-b2e9", "portal"]],
]);

function demoAiReady(): boolean {
  const provider = demoSettings.get("ai_provider")?.[0] ?? "anthropic";
  const p = DEMO_AI_PROVIDERS.find((x) => x.id === provider);
  if (!p) return false;
  if (p.id === "custom") return demoSettings.has("ai_base_url") && demoSettings.has("ai_model");
  return !p.key_field || demoSettings.has(p.key_field);
}

function settingsView(): SettingsGroup[] {
  return SETTING_GROUPS.map(([group, title, fields]) => ({
    group, title,
    fields: fields.map(([key, label, secret, placeholder, options]) => {
      const v = demoSettings.get(key);
      return { key, label, secret, placeholder: placeholder ?? "", options: options ?? [], source: v ? v[1] : "none",
        preview: v ? (secret ? `••••${v[0].slice(-4)}` : v[0]) : null };
    }),
  }));
}

let tracks: MusicTrack[] | null = null;
const getTracks = (): MusicTrack[] =>
  (tracks ??= [
    { id: "t1", title: "Floating Cities", artist: "Kevin MacLeod", mood: "calm", duration_s: 192.4,
      source: "Wikimedia Commons", source_page: "https://commons.wikimedia.org/wiki/File:Example_demo.ogg",
      license: "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0)",
      attribution: 'Music: "Floating Cities" by Kevin MacLeod, CC BY 4.0 https://creativecommons.org/licenses/by/4.0' },
    { id: "t2", title: "Gymnopédie No. 1", artist: "Erik Satie (Musopen recording)", mood: "calm", duration_s: 201.0,
      source: "Wikimedia Commons", source_page: "https://commons.wikimedia.org/wiki/File:Example_demo_2.ogg",
      license: "Public domain", attribution: null },
  ]);

// ---- Per-platform funnels: live demo posts plus a deterministic history of older posts ----

const STAGE_ORDER = ["planned", "created", "approved", "scheduled", "published"] as const;
const HISTORY: Record<Platform, { n: number; formats: PostFormat[]; viewsBase: number }> = {
  facebook: { n: 40, formats: ["reel", "reel", "photo", "text", "story", "video", "photo"], viewsBase: 9_000 },
  instagram: { n: 28, formats: ["reel"], viewsBase: 6_500 },
  youtube: { n: 22, formats: ["reel"], viewsBase: 11_000 },
};
const HISTORY_TITLES = [
  "How big is the Sun, really?", "The coldest place in the universe", "Why Mars is red", "A year on Mercury",
  "The Moon is drifting away", "Neutron stars in 30 seconds", "Jupiter's Great Red Spot is shrinking",
  "What is a light-year?", "Saturn's rings are disappearing", "The loudest sound in space",
];

/** Same stage rules as item_stage() in backend/app/api/routes/platforms.py. */
function demoStage(status: ItemStatus, pub: PublishStatus | undefined, now: number): [number, PlatformPost["state"]] {
  if (pub) {
    if (pub.status === "published" || (pub.status === "scheduled" && pub.scheduled_for && Date.parse(pub.scheduled_for) <= now))
      return [4, "published"];
    if (pub.status === "scheduled" || pub.status === "queued") return [3, "scheduled"];
    if (pub.status === "error") return [2, "failed"];
    return [2, "publishing"];
  }
  if (status === "publishing") return [2, "publishing"];
  if (status === "done") return [2, "not_sent"];
  if (status === "rejected") return [1, "rejected"];
  if (status === "awaiting_approval" || status === "deciding") return [1, "review"];
  if (status === "failed") return [0, "failed"];
  return [0, "creating"];
}

function platformOverview(platform: Platform): PlatformOverview {
  const now = Date.now();
  getRuns();
  const posts: PlatformPost[] = [];
  for (const r of getRuns())
    for (const i of r.items) {
      if (!i.platforms.includes(platform) || r.plannedAt > now) continue;
      const visible = i.publishFrom === undefined || i.publishFrom <= now ? i.publish : [];
      const pub = visible.find((x) => x.platform === platform);
      const [stage, state] = demoStage(statusOf(i, now), pub, now);
      const views = state === "published" ? Math.round(HISTORY[platform].viewsBase * (0.6 + (i.title.length % 7) / 7)) : 0;
      posts.push({ id: i.id, title: i.title, format: i.format, stage: STAGE_ORDER[stage], state,
        planned_at: new Date(r.createdAt).toISOString(), scheduled_for: pub?.scheduled_for ?? null,
        permalink: pub?.permalink ?? null, error: pub?.error ?? null, views, likes: Math.round(views * 0.04) });
    }
  const h = HISTORY[platform];
  for (let k = 0; k < h.n; k++) {
    // deterministic mix: mostly published, a few rejected / failed / scheduled
    const roll = (k * 37 + platform.length * 11) % 20;
    const [stage, state]: [number, PlatformPost["state"]] =
      roll === 0 ? [1, "rejected"] : roll === 1 ? [2, "failed"] : roll === 2 ? [3, "scheduled"] : roll === 3 ? [1, "rejected"] : [4, "published"];
    const views = state === "published" ? Math.round(h.viewsBase * (0.3 + ((k * 53) % 17) / 8)) : 0;
    posts.push({ id: `${platform}-h${k}`, title: HISTORY_TITLES[k % HISTORY_TITLES.length], format: h.formats[k % h.formats.length],
      stage: STAGE_ORDER[stage], state, planned_at: new Date(t0 - (2 + k * 0.6) * DAY).toISOString(),
      scheduled_for: new Date(t0 - (1 + k * 0.6) * DAY).toISOString(),
      permalink: state === "published" ? `https://${platform}.com/demo` : null,
      error: state === "failed" ? (platform === "instagram" ? "Instagram API error 429: content_publishing_limit reached"
        : "Video processing failed on the platform; retried 3 times") : null,
      views, likes: Math.round(views * 0.045) });
  }
  const reached = [0, 0, 0, 0, 0];
  const nowCounts: Record<string, number> = {};
  const formats: Partial<Record<PostFormat, number>> = {};
  for (const x of posts) {
    for (let st = 0; st <= STAGE_ORDER.indexOf(x.stage); st++) reached[st]++;
    nowCounts[x.state] = (nowCounts[x.state] ?? 0) + 1;
    formats[x.format] = (formats[x.format] ?? 0) + 1;
  }
  const views = posts.reduce((n, x) => n + x.views, 0);
  const labels = ["Planned", "Created", "Approved", "Scheduled", "Published"];
  return {
    platform, days: 30,
    accounts: DEMO_ACCOUNTS.filter((a) => a.platform === platform).map((a) => ({ id: a.id, display_name: a.display_name, status: a.status })),
    funnel: STAGE_ORDER.map((stage, i) => ({ stage, label: labels[i], count: reached[i],
      rate_from_previous: i && reached[i - 1] ? Math.round((reached[i] / reached[i - 1]) * 1000) / 1000 : null })),
    now: { creating: nowCounts.creating ?? 0, review: nowCounts.review ?? 0,
      waiting_to_publish: (nowCounts.publishing ?? 0) + (nowCounts.scheduled ?? 0), rejected: nowCounts.rejected ?? 0,
      failed: (nowCounts.failed ?? 0) + (nowCounts.not_sent ?? 0) },
    totals: { views, likes: Math.round(views * 0.045), comments: Math.round(views * 0.006),
      shares: Math.round(views * (platform === "facebook" ? 0.012 : 0.004)), published_posts: reached[4] },
    formats,
    daily: (() => {
      // shape from the sample analytics series, scaled so the days add up to the total views
      const series = dailyViews().filter((d) => d.platform === platform);
      const sum = series.reduce((t, d) => t + d.views, 0) || 1;
      return series.map((d) => ({ day: d.day, views: Math.round((d.views * views) / sum) }));
    })(),
    top_posts: [...posts].filter((x) => x.views > 0).sort((a, b) => b.views - a.views).slice(0, 5),
    posts: [...posts].sort((a, b) => b.planned_at.localeCompare(a.planned_at)).slice(0, 100),
  };
}

let seeded: DemoRun[] | null = null;
const getRuns = (): DemoRun[] => (seeded ??= seedRuns());

function statusOf(item: DemoItem, now = Date.now()): ItemStatus {
  let current = item.timeline[0][1];
  for (const [at, status] of item.timeline) if (at <= now) current = status;
  return current;
}

function toRunItem(item: DemoItem, now: number): RunItem {
  const visiblePublish = item.publishFrom === undefined || item.publishFrom <= now ? item.publish : [];
  return {
    id: item.id, format: item.format, title: item.title, hook: item.hook, platforms: item.platforms,
    compliance: item.compliance ?? CLEAN,
    publish_at: new Date(item.publishAt).toISOString(), status: statusOf(item, now), publish: visiblePublish,
  };
}

const wait = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(v), 150));

function findItem(id: string): DemoItem {
  for (const r of getRuns()) for (const i of r.items) if (i.id === id) return i;
  throw new Error(`demo item ${id} not found`);
}

function dailyViews(): DailyViews[] {
  getRuns(); // fixes t0
  const out: DailyViews[] = [];
  const base: Record<Platform, number> = { youtube: 4200, instagram: 2600, facebook: 1300 };
  for (let d = 29; d >= 0; d--) {
    const day = new Date(t0 - d * DAY).toISOString().slice(0, 10);
    for (const p of ALL) {
      const growth = 1 + (29 - d) * 0.045;
      const wobble = 1 + 0.18 * Math.sin((d + p.length) * 1.3);
      out.push({ day, platform: p, views: Math.round(base[p] * growth * wobble) });
    }
  }
  return out;
}

// ---- Automation agents (mirror backend/app/automation/) ----

let autopilotState: AutopilotSettings | null = null;
const getAutopilot = (): AutopilotSettings => (autopilotState ??= {
  enabled: true, min_queue: 6, retry_failed: true, cross_post: true, last_tick_at: new Date(Date.now() - 9 * 60_000).toISOString(),
  insights: { posts_analyzed: 41, best_hours_utc: [13, 15, 3], updated_at: new Date(Date.now() - 2 * 3600_000).toISOString(),
    top_formats: [{ format: "reel", avg_views: 18400, posts: 29 }, { format: "photo", avg_views: 6100, posts: 7 },
      { format: "text", avg_views: 2300, posts: 5 }] },
});
let targets: ShareTarget[] | null = null;
const getTargets = (): ShareTarget[] => (targets ??= [
  { id: "t-1", name: "Astronomy Lovers India", url: "https://www.facebook.com/groups/example-astronomy", kind: "group", notes: "Links only on weekends" },
  { id: "t-2", name: "Space Science Hindi", url: "https://www.facebook.com/groups/example-space-hindi", kind: "group", notes: null },
]);
const drafts = new Map<string, { id: string; target_id: string; text: string; shared_at: string | null }[]>();
let starter: StarterStatus = { state: "idle" };
let clipJobs: ClipJob[] | null = null;
const getClipJobs = (): ClipJob[] => (clipJobs ??= [{
  id: "clip-demo", brief_id: "demo-brief", run_id: null, source_url: "https://www.youtube.com/watch?v=demo", source_title: "Live Q&A: ask an astronomer",
  uploaded: false, max_clips: 4, max_minutes: 90, status: "done", progress: "4 clips are waiting for your approval", error: null,
  created_at: new Date(Date.now() - 3 * 3600_000).toISOString(), clips: [
    { item_id: "d1", title: "How far is the nearest star, really?", start: 734, end: 771, score: 9 },
    { item_id: "d2", title: "The one question astronomers can't answer", start: 2280, end: 2322, score: 8 },
    { item_id: "d3", title: "Can you see Saturn's rings with binoculars?", start: 3105, end: 3133, score: 8 },
    { item_id: "d4", title: "What a black hole would do to Earth", start: 4410, end: 4458, score: 7 }] }]);

function agentFeed(now: number): AgentFeedItem[] {
  const m = (min: number) => new Date(now - min * 60_000).toISOString();
  const auto: AgentFeedItem[] = [
    { at: m(9), agent: "autopilot", kind: "started_run", message: "Started a run for “Space facts”: 3 posts in the pipeline, target 9 (raised: the views goal is behind)." },
    { at: m(38), agent: "distributor", kind: "cross_posted", message: "Shared “Saturn's rings are disappearing” (20,700 views) to your Page Cosmos Hindi." },
    { at: m(40), agent: "analyst", kind: "top_post", message: "Top post this week on youtube: “Saturn's rings are disappearing” with 25,300 views." },
    { at: m(41), agent: "analyst", kind: "insights", message: "Best posting hours so far (UTC): 13:00, 15:00, 03:00. Schedule posts at these hours where possible." },
    { at: m(70), agent: "autopilot", kind: "retried", message: "Retrying a failed instagram post in 10 minutes." },
  ];
  const posts: AgentFeedItem[] = [];
  for (const r of getRuns()) for (const i of r.items)
    for (const e of i.log ?? []) if (e.at <= now)
      posts.push({ at: new Date(e.at).toISOString(), agent: e.actor, kind: e.kind, message: e.kind.replace(/_/g, " "), post: i.title, item_id: i.id });
  return [...auto, ...posts].sort((a, b) => b.at.localeCompare(a.at)).slice(0, 40);
}

export const demoApi: StudioApi = {
  health: async () => {
    const tg = demoSettings.has("telegram_bot_token") && demoSettings.has("telegram_chat_id");
    const checks: HealthCheck[] = [
      { id: "db", label: "Database", status: "ok", detail: "Reachable", fix: null },
      { id: "redis", label: "Task queue (Redis)", status: "ok", detail: "Reachable", fix: null },
      { id: "worker_beat", label: "Scheduler (timed jobs)", status: "ok", detail: "Last seen just now", fix: null },
      { id: "worker_sync", label: "Background worker", status: "ok", detail: "Last seen just now", fix: null },
      { id: "worker_agents", label: "AI agents worker", status: "ok", detail: "Last seen 1 min ago", fix: null },
      { id: "worker_publish", label: "Posting worker", status: "ok", detail: "Last seen just now", fix: null },
      { id: "queues", label: "Waiting tasks", status: "ok", detail: "agents: 1, publish: 0, sync: 0", fix: null },
      { id: "ai", label: "AI", status: "ok", detail: "anthropic: 37 of 300 calls today, 412,880 tokens", fix: null },
      { id: "disk", label: "Disk space", status: "ok", detail: "61.4 GB free (77%)", fix: null },
      { id: "accounts", label: "Connected accounts", status: "ok", detail: "3 connected", fix: null },
      { id: "posting", label: "Posting", status: "warn", detail: "1 failed post(s)", fix: "See Runs for the reason; Autopilot retries once by itself" },
      { id: "alerts", label: "Phone alerts", status: tg ? "ok" : "warn", detail: tg ? "Telegram is set up" : "Not set up",
        fix: tg ? null : "Set up free Telegram alerts below" },
    ];
    return wait({ status: "warn" as const, checks, checked_at: new Date().toISOString() });
  },
  calendar: async (start: string, days = 7) => {
    const from = Date.parse(start), to = from + days * DAY;
    const entries: CalendarEntry[] = [];
    for (const r of await demoApi.runs()) for (const i of r.items) {
      for (const j of i.publish) {
        const at = j.scheduled_for ? Date.parse(j.scheduled_for) : NaN;
        if (at >= from && at < to) entries.push({ id: `${i.id}-${j.platform}`, item_id: i.id, title: i.title, format: i.format,
          platform: j.platform, at: new Date(at).toISOString(), status: j.status, permalink: j.permalink });
      }
      const at = i.publish_at ? Date.parse(i.publish_at) : NaN;
      if (i.status === "awaiting_approval" && at >= from && at < to)
        entries.push({ id: `w-${i.id}`, item_id: i.id, title: i.title, format: i.format, platform: null,
          at: new Date(at).toISOString(), status: "awaiting_approval", permalink: null });
    }
    return wait({ entries: entries.sort((a, b) => a.at.localeCompare(b.at)) });
  },
  aiUsage: () => wait({ calls: 37, tokens: 412_880, limit: Number(demoSettings.get("ai_daily_call_limit")?.[0] || 0),
    day: new Date().toISOString().slice(0, 10) }),
  decideMany: async (ids: string[], decision: "approved" | "rejected", notes = "") => {
    const out: BulkResult = { done: [], skipped: [] };
    for (const id of ids) {
      try { await demoApi.decide(id, decision, notes); out.done.push(id); }
      catch (e) { out.skipped.push({ item_id: id, reason: (e as Error).message }); }
    }
    return out;
  },
  myWorkspaces: () => wait([DEMO_WORKSPACE]),
  createWorkspace: () => wait(DEMO_WORKSPACE),

  runs: () => {
    const now = Date.now();
    return wait(
      [...getRuns()].sort((a, b) => b.createdAt - a.createdAt).map<AgentRun>((r) => ({
        id: r.id,
        status: r.plannedAt <= now ? "producing" : "planning",
        created_at: new Date(r.createdAt).toISOString(),
        niche: r.niche,
        strategy_notes: r.plannedAt <= now ? r.strategyNotes : null,
        items: r.plannedAt <= now ? r.items.map((i) => toRunItem(i, now)) : [],
      })),
    );
  },

  briefs: () => wait([...getBriefs()]),

  createBrief: (input: BriefInput) => {
    try {
      const brief = toBrief(nextId("brief"), input);
      getBriefs().push(brief);
      return wait(brief);
    } catch (e) {
      return Promise.reject(e);
    }
  },

  updateBrief: (id: string, input: BriefInput) => {
    const list = getBriefs();
    const i = list.findIndex((b) => b.id === id);
    if (i < 0) return Promise.reject(new Error("brief not found"));
    try {
      list[i] = toBrief(id, input);
      return wait(list[i]);
    } catch (e) {
      return Promise.reject(e);
    }
  },

  deleteBrief: (id: string) => {
    briefs = getBriefs().filter((b) => b.id !== id);
    return wait(undefined);
  },

  /** Simulates the agents: Strategist ~6 s, then each post drafts and renders, staggered. */
  startRun: (briefId: string) => {
    const now = Date.now();
    const brief = getBriefs().find((b) => b.id === briefId) ?? getBriefs()[0];
    const planned = now + 6 * SEC;
    const formats = brief.formats.length ? brief.formats : (["reel"] as PostFormat[]);
    const picks: [PostFormat, string[], Partial<DemoItem>][] = [
      ["reel", IDEAS[6], {}],
      ["photo", IDEAS[7], { overlay: "You are made of star stuff" }],
      ["text", ["What would you name a new planet?", "Astronomers find new worlds every week."],
        { caption: "Astronomers confirmed more than 200 new exoplanets this year. Most get catalogue names " +
          "like TOI-1452 b. If you could name the next one, what would you call it and why?" }],
      ["story", IDEAS[5], { overlay: "Space is −270 °C. Sunlight still burns." }],
      ["video", ["The 10 biggest things in the universe", "Ranked by size, from a star to a supercluster."], {}],
    ];
    const chosen = picks.filter(([f]) => formats.includes(f));
    const logSteps = (item: DemoItem) => {
      const [[draftAt], ...rest] = item.timeline;
      const reviewAt = rest[rest.length - 1][0];
      ev(item, planned, "strategist", "planned", { format: item.format, platforms: item.platforms, why_now: WHY });
      ev(item, draftAt + 2 * SEC, "creator", "drafted", { draft: 1, title: item.title });
      ev(item, draftAt + 5 * SEC, "rules", "rules_passed");
      const media = item.format === "text" ? "none" : item.format === "photo" || item.format === "story" ? "image" : "video";
      ev(item, reviewAt, "renderer", "rendered", { media_type: media, duration_s: item.format === "video" ? 240 : 45, music: null });
      ev(item, reviewAt, "system", "review_requested", { blocked: false });
    };
    const items = (chosen.length ? chosen : [picks[0]]).map<DemoItem>(([format, [title, hook], extra], i) => {
      const start = planned + i * 3 * SEC;
      const renders = format !== "text";
      return {
        id: nextId("item"), format, title, hook, ...extra,
        platforms: FACEBOOK_ONLY_FORMATS.includes(format) ? ["facebook"] : brief.platforms,
        publishAt: now + (i + 1) * 6 * HOUR,
        timeline: renders
          ? [[start, "drafting"], [start + 6 * SEC, "rendering"], [start + (format === "video" ? 20 : 12) * SEC, "awaiting_approval"]]
          : [[start, "drafting"], [start + 6 * SEC, "awaiting_approval"]],
        publish: [],
      };
    });
    items.forEach(logSteps);
    const run: DemoRun = {
      id: nextId("run"), createdAt: now, niche: brief.niche, plannedAt: planned, items,
      strategyNotes: "Reels and photos drove 80% of last week's views; keeping 3 reels and 2 photos a day, " +
        "adding stories in the evening when followers are online.",
    };
    getRuns().push(run);
    return wait({ run_id: run.id });
  },

  approvals: () => {
    const now = Date.now();
    const pending: ApprovalItem[] = [];
    for (const r of getRuns())
      for (const i of r.items)
        if (statusOf(i, now) === "awaiting_approval")
          pending.push({
            id: i.id,
            format: i.format,
            idea: { working_title: i.title, hook: i.hook, target_platforms: i.platforms,
              suggested_publish_at: new Date(i.publishAt).toISOString() },
            script: i.format === "reel" || i.format === "video"
              ? { title: i.title, description: i.hook, hashtags: ["#space", "#astronomy"], scenes: [{ voiceover: i.hook }] }
              : { title: i.title, caption: i.caption ?? i.hook, overlay_text: i.overlay ?? "", hashtags: ["#space"] },
            media_type: i.format === "text" ? "none" : i.format === "photo" || i.format === "story" ? "image" : "video",
            preview_url: null,
            compliance: i.compliance ?? CLEAN,
          });
    return wait(pending);
  },

  decide: (id: string, decision: Decision) => {
    const item = findItem(id);
    const now = Date.now();
    const blocking = item.compliance?.issues.filter((i) => i.severity === "block") ?? [];
    if (decision === "approved" && blocking.length)  // same refusal as the API (409)
      return Promise.reject(new Error("Can't approve: the rules check found problems that would hurt monetization. " +
        "Request changes or reject. " + blocking.map((i) => i.message).join(" ")));
    ev(item, now, "reviewer", "decision", { decision, notes: "" });
    if (decision === "revise") {
      const n = (item.log ?? []).filter((e) => e.kind === "drafted").length + 1;
      ev(item, now + 2 * SEC, "creator", "drafted", { draft: n, title: item.title });
      ev(item, now + 5 * SEC, "rules", "rules_passed");
      ev(item, now + 14 * SEC, "system", "review_requested", { blocked: false });
      // the Creator's rewrite drops the bait; the demo shows the redraft passing the check
      item.compliance = CLEAN;
      if (item.hook.startsWith("Comment YES")) item.hook = "NASA turned pressure waves from Perseus into sound.";
    }
    if (decision === "approved") {
      item.timeline.push([now, "publishing"], [now + 5 * SEC, "done"]);
      item.publishFrom = now + 5 * SEC;
      // Instagram, Facebook photos and stories wait in our scheduler; the rest Facebook/YouTube hold.
      const ours = (p: Platform) => p === "instagram" || item.format === "photo" || item.format === "story";
      item.publish = item.platforms.map((p) =>
        job(p, ours(p) ? "queued" : "scheduled", Math.max(item.publishAt, now + HOUR), null, item.format));
      ev(item, now + SEC, "publisher", "publish_planned", {
        posts: item.platforms.map((p) => ({ platform: p, publish_at: new Date(Math.max(item.publishAt, now + HOUR)).toISOString() })) });
      for (const pub of item.publish)
        ev(item, now + 5 * SEC, ours(pub.platform) ? "publisher" : "platform", pub.status,
          { platform: pub.platform, permalink: pub.permalink, publish_at: pub.scheduled_for });
    } else if (decision === "revise") {
      item.timeline.push(...(item.format === "text"
        ? [[now, "drafting"], [now + 6 * SEC, "awaiting_approval"]] as [number, ItemStatus][]
        : [[now, "drafting"], [now + 6 * SEC, "rendering"], [now + 14 * SEC, "awaiting_approval"]] as [number, ItemStatus][]));
    } else {
      item.timeline.push([now, "rejected"]);
    }
    return wait({ ok: true });
  },

  accounts: () => wait([...DEMO_ACCOUNTS]),

  platform: (platform: Platform) => wait(platformOverview(platform)),
  activity: (itemId: string) => {
    const now = Date.now();
    let item: DemoItem | undefined;
    for (const r of getRuns()) item ??= r.items.find((i) => i.id === itemId);
    const events: ActivityEvent[] = (item?.log ?? []).filter((e) => e.at <= now).sort((a, b) => a.at - b.at)
      .map((e, i) => ({ id: `${itemId}-e${i}`, at: new Date(e.at).toISOString(), actor: e.actor, kind: e.kind,
        message: e.kind, data: e.data }));
    return wait(events);
  },
  me: () => wait({ user_id: "demo-user", is_admin: true }),
  setup: () => {
    const has = (k: string) => demoSettings.has(k);
    const status: SetupStatus = {
      is_admin: true,
      redirect_urls: { meta: "https://api.your-domain.com/api/accounts/meta/callback",
        google: "https://api.your-domain.com/api/accounts/youtube/callback" },
      steps: [
        { id: "ai", title: "Choose an AI model and add its key", done: demoAiReady(), optional: false, href: "/ai" },
        { id: "storage", title: "Connect media storage (S3 or R2)",
          done: has("s3_bucket") && has("aws_access_key_id") && has("aws_secret_access_key"), optional: false, href: "/setup#storage" },
        { id: "pexels", title: "Add a free Pexels or Pixabay key for stock photos and video", done: has("pexels_api_key") || has("pixabay_api_key"), optional: false, href: "/ai#visuals" },
        { id: "meta_app", title: "Add your Meta app ID and secret", done: has("meta_app_id") && has("meta_app_secret"), optional: false, href: "/setup#meta" },
        { id: "facebook", title: "Connect your Facebook Page", done: DEMO_ACCOUNTS.some((a) => a.platform === "facebook"), optional: false, href: "/accounts" },
        { id: "brief", title: "Create a channel brief", done: getBriefs().length > 0, optional: false, href: "/briefs" },
        { id: "music", title: "Add licensed background music (needed for videos)", done: getTracks().length > 0, optional: true, href: "/music" },
        { id: "voice", title: "Choose a voice for videos (free voices work without a key)", done: true, optional: true, href: "/ai#voice" },
        { id: "goal", title: "Set a views goal", done: getGoals().length > 0, optional: true, href: "/analytics" },
      ],
    };
    return wait(status);
  },
  settings: () => wait(settingsView()),
  saveSettings: (values: Record<string, string | null>) => {
    for (const [k, v] of Object.entries(values)) {
      if (v && v.trim()) demoSettings.set(k, [v.trim(), "portal"]);
      else demoSettings.delete(k);
    }
    return wait(settingsView());
  },
  teamMembers: () => wait([{ id: "demo-user", email: "you@example.com", is_admin: true, created_at: new Date().toISOString() }]),
  addTeamMember: (body: { email: string }) => wait({ id: nextId("user"), email: body.email }),
  changePassword: () => wait({ ok: true }),
  clipJobs: () => wait([...getClipJobs()]),
  clipLink: (body) => {
    const job: ClipJob = { id: nextId("clip"), brief_id: body.brief_id, run_id: null, source_url: body.url, source_title: null,
      uploaded: false, max_clips: body.max_clips, max_minutes: body.max_minutes, status: "queued", progress: null, error: null,
      clips: [], created_at: new Date().toISOString() };
    getClipJobs().unshift(job);
    const steps: [ClipJob["status"], string][] = [["fetching", "Reading the video"], ["transcribing", "Getting the words from the video's subtitles"],
      ["picking", "Finding the best moments"], ["rendering", "Making clip 2 of 3"]];
    steps.forEach(([status, progress], i) => setTimeout(() => Object.assign(job, { status, progress, source_title: "My 1-hour podcast: Space myths" }), 1500 * (i + 1)));
    setTimeout(() => Object.assign(job, { status: "done", progress: "3 clips are waiting for your approval", clips: [
      { item_id: "c1", title: "The Moon is drifting away", start: 312, end: 348, score: 9 },
      { item_id: "c2", title: "Why Venus spins backwards", start: 1204, end: 1241, score: 8 },
      { item_id: "c3", title: "Nobody has seen this side", start: 2630, end: 2662, score: 7 }] }), 1500 * 6);
    return wait({ ...job });
  },
  clipUpload: () => Promise.reject(new Error("Uploading is off in the preview; use a link")),
  addLesson: (briefId: string, text: string) => {
    const b = getBriefs().find((x) => x.id === briefId)!;
    b.lessons = [...(b.lessons ?? []), { id: nextId("lesson"), text, source: "you", at: new Date().toISOString() }];
    return wait({ ...b });
  },
  deleteLesson: (briefId: string, lessonId: string) => {
    const b = getBriefs().find((x) => x.id === briefId)!;
    b.lessons = (b.lessons ?? []).filter((l) => l.id !== lessonId);
    return wait({ ...b });
  },
  autopilot: () => wait({ ...getAutopilot() }),
  updateAutopilot: (body) => {
    autopilotState = { ...getAutopilot(), ...body };
    return wait({ ...getAutopilot() });
  },
  runAutopilotNow: () => {
    getAutopilot().last_tick_at = new Date().toISOString();
    return wait({ ok: true });
  },
  playbook: () => wait(playbookDemo as unknown as Playbook),
  agentsOverview: async () => {
    const now = Date.now();
    const runs = await demoApi.runs();
    const count = (st: string) => runs.flatMap((r) => r.items).filter((i) => i.status === st).length;
    const jobs = runs.flatMap((r) => r.items.flatMap((i) => i.publish));
    const ap = getAutopilot();
    return {
      agents: {
        autopilot: { enabled: ap.enabled, last_run_at: ap.last_tick_at },
        strategist: { planning: runs.filter((r) => r.status === "planning").length },
        creator: { writing: count("drafting") },
        rules: { flagged: runs.flatMap((r) => r.items).filter((i) => i.status === "awaiting_approval" && i.compliance && !i.compliance.ok).length },
        renderer: { rendering: count("rendering") },
        reviewer: { waiting: count("awaiting_approval") },
        publisher: { queued: jobs.filter((j) => j.status === "queued" || j.status === "pending").length,
          scheduled: jobs.filter((j) => j.status === "scheduled").length + 4, failed: jobs.filter((j) => j.status === "error").length },
        platforms: { published_7d: { facebook: 14, instagram: 9, youtube: 9 } },
        analyst: { insights: ap.insights },
        clipper: { running: getClipJobs().filter((j) => !["done", "failed"].includes(j.status)).length, clips_7d: 4 },
        distributor: { cross_posts_7d: 3, share_drafts_open: [...drafts.values()].flat().filter((d) => !d.shared_at).length,
          shared: [...drafts.values()].flat().filter((d) => d.shared_at).length + 5, cross_post_on: ap.cross_post },
      },
      feed: agentFeed(now),
    };
  },
  shareTargets: () => wait([...getTargets()]),
  addShareTarget: (body) => {
    const t: ShareTarget = { id: nextId("target"), name: body.name, url: body.url, kind: body.kind as ShareTarget["kind"], notes: body.notes || null };
    getTargets().push(t);
    return wait(t);
  },
  deleteShareTarget: (id: string) => {
    targets = getTargets().filter((t) => t.id !== id);
    return wait(undefined);
  },
  shareKit: async () => {
    const posts = (await demoApi.platform("facebook")).top_posts.slice(0, 4);
    const yt = (await demoApi.platform("youtube")).top_posts.slice(0, 2);
    return [...posts.map((p) => ({ ...p, platform: "facebook" as Platform })), ...yt.map((p) => ({ ...p, platform: "youtube" as Platform }))]
      .map((p, i) => ({ job_id: `job-${p.platform}-${p.id}`, platform: p.platform, permalink: p.permalink ?? "https://www.facebook.com/",
        format: p.format, title: p.title, published_at: new Date(Date.now() - (i + 1) * 20 * 3600_000).toISOString(),
        drafts: drafts.get(`job-${p.platform}-${p.id}`) ?? [] }));
  },
  writeShareDrafts: (jobId: string) => {
    const have = drafts.get(jobId) ?? [];
    const todo = getTargets().filter((t) => !have.some((d) => d.target_id === t.id));
    const lines = ["A short, surprising fact for anyone who loves the night sky — worth a minute.",
      "इस group के सदस्यों ने पिछले हफ़्ते यही पूछा था; यह छोटा वीडियो जवाब देता है।"];
    drafts.set(jobId, [...have, ...todo.map((t, i) => ({ id: nextId("draft"), target_id: t.id, text: lines[i % 2], shared_at: null }))]);
    return wait({ written: todo.length });
  },
  editShareDraft: (id: string, text: string) => {
    for (const list of drafts.values()) for (const d of list) if (d.id === id) d.text = text;
    return wait({ ok: true });
  },
  markShared: (id: string) => {
    for (const list of drafts.values()) for (const d of list) if (d.id === id) d.shared_at = new Date().toISOString();
    return wait({ ok: true });
  },
  musicStarterPack: () => {
    starter = { state: "running", mood: "calm", added: 0 };
    setTimeout(() => {
      for (const [title, mood] of [["Evening Fall (Piano)", "calm"], ["Happy Alley", "uplifting"], ["Epic Trailer", "dramatic"],
        ["Immersed", "mysterious"], ["Casa Bossa Nova", "lofi"], ["Happy Bee", "energetic"]] as [string, Mood][])
        getTracks().push({ id: nextId("track"), title, artist: "Kevin MacLeod", mood, duration_s: 150, source: "Wikimedia Commons",
          source_page: "https://commons.wikimedia.org/", license: "CC BY 3.0 (https://creativecommons.org/licenses/by/3.0)",
          attribution: `Music: "${title}" by Kevin MacLeod, CC BY 3.0` });
      starter = { state: "done", added: 6, skipped: 3 };
    }, 2500);
    return wait({ ...starter });
  },
  musicStarterStatus: () => wait({ ...starter }),
  aiProviders: () => wait(DEMO_AI_PROVIDERS),
  aiModels: (provider: string) => {
    const p = DEMO_AI_PROVIDERS.find((x) => x.id === provider);
    if (p?.key_field && !demoSettings.has(p.key_field))
      return wait({ models: [] as string[], message: `Add your ${p.name} API key` });
    return wait({ models: DEMO_MODELS[provider] ?? [], message: null as string | null });
  },
  testSettings: (group: string) => {
    if (group === "ai") {
      const provider = demoSettings.get("ai_provider")?.[0] ?? "anthropic";
      const p = DEMO_AI_PROVIDERS.find((x) => x.id === provider)!;
      if (!demoAiReady()) return wait({ ok: false, message: p.needs_base_url && !p.key_field ? "Add the server's base URL" : `Add your ${p.name} API key` });
      const model = demoSettings.get("ai_model")?.[0] || p.default_model;
      return wait({ ok: true, message: `${p.name} works. The agents will use ${model} (demo: no real request was made)` });
    }
    if (group === "voice") {
      const v = demoSettings.get("voice_provider")?.[0] ?? "auto";
      if ((v === "elevenlabs") && !demoSettings.has("elevenlabs_api_key")) return wait({ ok: false, message: "Add your ElevenLabs key" });
      if (v === "openai" && !demoSettings.has("openai_api_key")) return wait({ ok: false, message: "OpenAI voices use your OpenAI key: add it under AI model" });
      return wait({ ok: true, message: "Voice works (demo: no real request was made)" });
    }
    const fields = SETTING_GROUPS.find(([g]) => g === group)?.[2] ?? [];
    const missing = fields.filter(([key, , secret]) => secret && !demoSettings.has(key));
    if (group === "alerts" && !missing.length && !demoSettings.has("telegram_chat_id"))
      return wait({ ok: false, message: "Add the bot token and your chat id first" });
    if (group === "alerts" && !missing.length)
      return wait({ ok: true, message: "Sent a test message to your Telegram (demo: nothing was sent)" });
    return wait(missing.length
      ? { ok: false, message: `No ${missing.map(([, label]) => label).join(" or ")} saved` }
      : { ok: true, message: "Works (demo: no real request was made)" });
  },
  music: () => wait([...getTracks()]),
  addMusicFromCommons: (title: string, mood: Mood) => {
    if (/-SA|share/i.test(title))
      return Promise.reject(new Error("Not added: CC BY-SA 4.0: share-alike/copyleft would apply to the whole video"));
    const name = title.replace(/^File:/, "").replace(/\.[a-z0-9]+$/i, "");
    const t: MusicTrack = { id: nextId("track"), title: name, artist: "Kevin MacLeod", mood, duration_s: 180,
      source: "Wikimedia Commons", source_page: `https://commons.wikimedia.org/wiki/${encodeURIComponent(title)}`,
      license: "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0)",
      attribution: `Music: "${name}" by Kevin MacLeod, CC BY 4.0 https://creativecommons.org/licenses/by/4.0` };
    getTracks().push(t);
    return wait(t);
  },
  uploadMusic: (form: FormData) => {
    const get = (k: string) => String(form.get(k) ?? "").trim();
    if (!get("license")) return Promise.reject(new Error("Describe the licence you hold for this track."));
    const t: MusicTrack = { id: nextId("track"), title: get("title"), artist: get("artist") || null,
      mood: get("mood") as Mood, duration_s: 150, source: get("source"), source_page: get("source_page") || null,
      license: get("license"), attribution: get("attribution") || null };
    getTracks().push(t);
    return wait(t);
  },
  deleteMusic: (id: string) => {
    tracks = getTracks().filter((t) => t.id !== id);
    return wait(undefined);
  },
  goals: () => wait(getGoals().map(({ goal, daily }) => goalProgress(goal, daily, isoDay(Date.now())))),
  createGoal: (input: GoalInput) => {
    const account = DEMO_ACCOUNTS.find((a) => a.id === input.social_account_id);
    if (!account) return Promise.reject(new Error("That account isn't connected to this workspace."));
    const goal = { id: nextId("goal"), metric: "views" as const, target: input.target, days: input.days,
      timezone: input.timezone, starts_on: input.starts_on,
      account: { id: account.id, platform: account.platform, display_name: account.display_name } };
    getGoals().unshift({ goal, daily: new Map() });
    return wait(goalProgress(goal, new Map(), isoDay(Date.now())));
  },
  deleteGoal: (id: string) => {
    goals = getGoals().filter((g) => g.goal.id !== id);
    return wait(undefined);
  },
  connectUrl: () => Promise.reject(new Error("Connecting accounts is disabled in demo mode")),
  dailyViews: () => wait(dailyViews()),
};
