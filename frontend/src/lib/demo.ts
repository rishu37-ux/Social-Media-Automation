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
  ItemStatus,
  Platform,
  PublishStatus,
  RunItem,
  SocialAccount,
  StudioApi,
} from "./api";
import type { Workspace } from "./session";

export const DEMO_WORKSPACE: Workspace = { id: "demo-ws", name: "Cosmos Shorts (demo)", role: "owner" };

const ALL: Platform[] = ["youtube", "instagram", "facebook"];
const SEC = 1000;
const HOUR = 3600 * SEC;
const DAY = 24 * HOUR;

interface DemoItem {
  id: string;
  title: string;
  hook: string;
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

const job = (platform: Platform, status: PublishStatus["status"], at: number, error: string | null = null): PublishStatus => ({
  platform,
  status,
  scheduled_for: new Date(at).toISOString(),
  permalink:
    status === "published" || status === "scheduled"
      ? platform === "youtube"
        ? "https://youtube.com/shorts/demo"
        : platform === "instagram"
          ? "https://instagram.com/reel/demo"
          : "https://facebook.com/reel/demo"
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

function seedRuns(): DemoRun[] {
  t0 = Date.now();
  const yesterday = t0 - 20 * HOUR;
  const itemsY: DemoItem[] = [
    {
      id: nextId("item"), title: IDEAS[0][0], hook: IDEAS[0][1], platforms: ALL, publishAt: t0 - 6 * HOUR,
      timeline: [[yesterday, "done"]],
      publish: [job("youtube", "published", t0 - 6 * HOUR), job("instagram", "published", t0 - 6 * HOUR),
        job("facebook", "published", t0 - 6 * HOUR)],
    },
    {
      id: nextId("item"), title: IDEAS[1][0], hook: IDEAS[1][1], platforms: ALL, publishAt: t0 + 5 * HOUR,
      timeline: [[yesterday, "done"]],
      publish: [job("youtube", "scheduled", t0 + 5 * HOUR), job("facebook", "scheduled", t0 + 5 * HOUR),
        job("instagram", "queued", t0 + 5 * HOUR)],
    },
    {
      id: nextId("item"), title: IDEAS[2][0], hook: IDEAS[2][1], platforms: ALL, publishAt: t0 + 1 * DAY,
      timeline: [[yesterday, "awaiting_approval"]], publish: [],
    },
    {
      id: nextId("item"), title: IDEAS[3][0], hook: IDEAS[3][1], platforms: ["youtube", "instagram"], publishAt: t0 + 2 * DAY,
      timeline: [[yesterday, "awaiting_approval"]], publish: [],
    },
    {
      id: nextId("item"), title: IDEAS[4][0], hook: IDEAS[4][1], platforms: ALL, publishAt: t0 - 2 * HOUR,
      timeline: [[yesterday, "failed"]],
      publish: [job("youtube", "published", t0 - 2 * HOUR), job("facebook", "published", t0 - 2 * HOUR),
        job("instagram", "error", t0 - 2 * HOUR, "Instagram API error 429: content_publishing_limit reached")],
    },
  ];
  const older = t0 - 3 * DAY;
  const itemsO: DemoItem[] = [IDEAS[5], IDEAS[6]].map(([title, hook], i) => ({
    id: nextId("item"), title, hook, platforms: ALL, publishAt: older + (i + 1) * DAY,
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
    videos_per_run: 5, banned_topics: ["astrology", "UFO conspiracies"], account_ids: ["a1", "a2", "a3"],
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
  return {
    id, niche: input.niche.trim(), audience: input.audience.trim(), tone: input.tone.trim(),
    language: input.language, platforms: [...platforms].sort(), videos_per_run: input.videos_per_run,
    banned_topics: input.banned_topics, style_guide: input.style_guide.trim(),
    account_ids: accounts.map((a) => a.id), auto_publish: input.auto_publish,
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
    id: item.id, title: item.title, hook: item.hook, platforms: item.platforms,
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

  /** Simulates the agents: Strategist ~6 s, then each video drafts and renders, staggered. */
  startRun: (briefId: string) => {
    const now = Date.now();
    const brief = getBriefs().find((b) => b.id === briefId) ?? getBriefs()[0];
    const planned = now + 6 * SEC;
    const picks = [IDEAS[6], IDEAS[7], IDEAS[5]];
    const items = picks.map<DemoItem>(([title, hook], i) => {
      const start = planned + i * 3 * SEC;
      return {
        id: nextId("item"), title, hook, platforms: brief.platforms, publishAt: now + (i + 1) * DAY,
        timeline: [[start, "drafting"], [start + 6 * SEC, "rendering"], [start + 14 * SEC, "awaiting_approval"]],
        publish: [],
      };
    });
    const run: DemoRun = {
      id: nextId("run"), createdAt: now, niche: brief.niche, plannedAt: planned, items,
      strategyNotes: "Leaning further into scale comparisons: last week's top 3 videos all compared sizes.",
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
            idea: { working_title: i.title, hook: i.hook, target_platforms: i.platforms,
              suggested_publish_at: new Date(i.publishAt).toISOString() },
            script: { title: i.title, description: i.hook, hashtags: ["#space", "#astronomy", "#shorts"],
              scenes: [{ voiceover: i.hook }] },
            preview_url: "",
          });
    return wait(pending);
  },

  decide: (id: string, decision: Decision) => {
    const item = findItem(id);
    const now = Date.now();
    if (decision === "approved") {
      item.timeline.push([now, "publishing"], [now + 5 * SEC, "done"]);
      item.publishFrom = now + 5 * SEC;
      item.publish = item.platforms.map((p) =>
        job(p, p === "instagram" ? "queued" : "scheduled", Math.max(item.publishAt, now + HOUR)));
    } else if (decision === "revise") {
      item.timeline.push([now, "drafting"], [now + 6 * SEC, "rendering"], [now + 14 * SEC, "awaiting_approval"]);
    } else {
      item.timeline.push([now, "rejected"]);
    }
    return wait({ ok: true });
  },

  accounts: () => wait([...DEMO_ACCOUNTS]),
  connectUrl: () => Promise.reject(new Error("Connecting accounts is disabled in demo mode")),
  dailyViews: () => wait(dailyViews()),
};
