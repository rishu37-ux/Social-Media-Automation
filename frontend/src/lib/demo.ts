// In-memory sample data for `npm run demo`. Nothing here talks to a server;
// state resets on page reload. Statuses follow the real item graph:
// drafting (Creator) -> rendering -> awaiting_approval -> publishing -> done.
import type {
  AgentRun,
  ApprovalItem,
  Brief,
  BriefInput,
  DailyViews,
  Decision,
  Goal,
  GoalInput,
  ItemStatus,
  Platform,
  PostFormat,
  PublishStatus,
  RulesReport,
  RunItem,
  SocialAccount,
  StudioApi,
} from "./api";
import { FACEBOOK_ONLY_FORMATS } from "./api";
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
    auto_publish: false,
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

export const demoApi: StudioApi = {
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
    if (decision === "revise") {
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
