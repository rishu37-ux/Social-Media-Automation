"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Icon, type IconName } from "@/components/icons";
import { api, type AgentsOverview, type AutopilotSettings } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

type AgentId = "clipper" | "autopilot" | "strategist" | "creator" | "rules" | "renderer" | "reviewer" | "publisher" | "platforms" | "analyst" | "distributor";

interface AgentInfo {
  id: AgentId;
  name: string;
  icon: IconName;
  role: string;
  does: string[];
  input: string;
  output: string;
  runs: string;
  ai?: boolean;
}

/** What each agent does. Mirrors backend/app/agents (per post) and backend/app/automation (studio-wide). */
const AGENTS: Record<AgentId, AgentInfo> = {
  clipper: { id: "clipper", name: "Clipper", icon: "film", role: "Reels from your long videos and streams", ai: true,
    does: ["Reads a video link, an uploaded file, or records a live stream while it runs",
      "Gets the words from the video's subtitles, or open-source speech recognition",
      "Picks stand-alone 15-60 s moments with a strong start; code checks every cut",
      "Makes vertical reels with captions and the hook on top; each one waits for your approval"],
    input: "Your video or live stream", output: "Ready reels in Approvals", runs: "When you start it on the Clipper page" },
  autopilot: { id: "autopilot", name: "Autopilot", icon: "bot", role: "Runs the studio on its own",
    does: ["Keeps enough posts in the pipeline; starts a new run from your briefs when it runs low",
      "Publishing without review is earned per page: only after 10 approvals in a row, and it pauses itself on a change request, rejection or rules block",
      "Raises the target when your views goal is behind", "Retries a failed post once", "Flags accounts that need reconnecting"],
    input: "Pipeline size, goals, failed posts", output: "New runs, retries, alerts", runs: "Every 30 minutes, when switched on" },
  strategist: { id: "strategist", name: "Strategist", icon: "target", role: "Plans what to post", ai: true,
    does: ["Picks topics, formats and posting times for the week", "Learns from the Analyst's notes and recent performance",
      "Follows the page brain's lessons from your feedback", "Central brain: avoids topics your other pages post this week",
      "Never repeats recent titles"], input: "Brief, Analyst notes, past titles", output: "A content plan (one idea per post)", runs: "At the start of each run" },
  creator: { id: "creator", name: "Creator", icon: "pen", role: "Writes each post", ai: true,
    does: ["Writes the script, caption or story text in your brief's tone and language", "Follows the page brain's lessons",
      "Rewrites when the rules check or you send it back; your notes become lessons for next time"],
    input: "One idea from the plan", output: "Script or post text", runs: "For every planned post" },
  rules: { id: "rules", name: "Rules check", icon: "shield", role: "Keeps posts within platform rules",
    does: ["Blocks engagement bait (English and Hindi), banned topics and copies of earlier posts",
      "Blocks music without a licence", "Sends problems back to the Creator automatically"],
    input: "Script, captions, media", output: "Pass, warning or block", runs: "After writing and after rendering" },
  renderer: { id: "renderer", name: "Renderer", icon: "film", role: "Makes the video or image",
    does: ["Voiceover (free Edge/Piper or ElevenLabs)", "Stock clips from Pexels and Pixabay", "Licensed music, burned-in captions, FFmpeg"],
    input: "Script", output: "Finished video or image", runs: "For every post that needs media" },
  reviewer: { id: "reviewer", name: "You", icon: "check", role: "Approve, send back or reject",
    does: ["See the finished post and the rules report", "Approve, or ask for changes in plain words",
      "Skipped only for briefs set to publish without review"], input: "Finished post", output: "Your decision", runs: "Whenever you open Approvals" },
  publisher: { id: "publisher", name: "Publisher", icon: "send", role: "Captions and schedules", ai: true,
    does: ["Writes platform-specific captions, titles and hashtags", "Schedules at the planned time, or queues it for our scheduler",
      "Re-checks every caption against the rules"], input: "Approved post", output: "Scheduled posts", runs: "After approval" },
  platforms: { id: "platforms", name: "Facebook · Instagram · YouTube", icon: "globe", role: "Official APIs only",
    does: ["Facebook Pages: reels, long videos, photos, text, stories", "Instagram Reels", "YouTube Shorts"],
    input: "Scheduled posts", output: "Live posts and their metrics", runs: "At each post's time; metrics every 3 hours" },
  analyst: { id: "analyst", name: "Analyst", icon: "chart", role: "Learns what works",
    does: ["Finds your best posting hours and strongest formats", "Spots this week's top posts",
      "Feeds its notes to the Strategist's next plan"], input: "Post metrics", output: "Insights", runs: "Every 6 hours, when Autopilot is on" },
  distributor: { id: "distributor", name: "Distributor", icon: "share", role: "Spreads strong posts",
    does: ["Shares strong Facebook posts to your other connected Pages (opt-in, a couple at a time)",
      "Writes a ready-to-share intro for each group you list in the Share kit",
      "Group sharing stays one click by a person: Facebook's API can't post to groups, and automatic group posting breaks its rules"],
    input: "Top posts, your groups", output: "Cross-posts, share texts", runs: "Every 6 hours; Share kit on demand" },
};

const LANES: { title: string; sub: string; nodes: AgentId[] }[] = [
  { title: "1 · Plan & create", sub: "AI agents turn your brief, or your own videos, into finished posts", nodes: ["clipper", "autopilot", "strategist", "creator", "rules", "renderer"] },
  { title: "2 · Approve & publish", sub: "Nothing goes out without your approval", nodes: ["reviewer", "publisher", "platforms"] },
  { title: "3 · Learn & grow", sub: "Results flow back into the next plan", nodes: ["analyst", "distributor"] },
];

function metric(id: AgentId, o?: AgentsOverview): { text: string; active: boolean; warn?: boolean } {
  if (!o) return { text: "…", active: false };
  const a = o.agents;
  switch (id) {
    case "clipper": return { text: a.clipper?.running ? `Cutting ${a.clipper.running} video${a.clipper.running > 1 ? "s" : ""}` : `${a.clipper?.clips_7d ?? 0} clips this week`, active: (a.clipper?.running ?? 0) > 0 };
    case "autopilot": return { text: a.autopilot.enabled ? "On" : "Off", active: a.autopilot.enabled };
    case "strategist": return { text: a.strategist.planning ? `Planning ${a.strategist.planning} run${a.strategist.planning > 1 ? "s" : ""}` : "Idle", active: a.strategist.planning > 0 };
    case "creator": return { text: a.creator.writing ? `Writing ${a.creator.writing}` : "Idle", active: a.creator.writing > 0 };
    case "rules": return { text: a.rules.flagged ? `${a.rules.flagged} flagged` : "All clear", active: false, warn: a.rules.flagged > 0 };
    case "renderer": return { text: a.renderer.rendering ? `Rendering ${a.renderer.rendering}` : "Idle", active: a.renderer.rendering > 0 };
    case "reviewer": return { text: a.reviewer.waiting ? `${a.reviewer.waiting} waiting for you` : "Nothing waiting", active: false, warn: a.reviewer.waiting > 0 };
    case "publisher": return { text: `${a.publisher.queued + a.publisher.scheduled} scheduled` + (a.publisher.failed ? ` · ${a.publisher.failed} failed` : ""), active: a.publisher.queued > 0, warn: a.publisher.failed > 0 };
    case "platforms": {
      const total = Object.values(a.platforms.published_7d).reduce((x, y) => x + (y ?? 0), 0);
      return { text: `${total} published this week`, active: false };
    }
    case "analyst": return { text: a.analyst.insights?.best_hours_utc?.length ? `Best hours ${a.analyst.insights.best_hours_utc.map((h) => `${String(h).padStart(2, "0")}:00`).join(", ")} UTC` : "Waiting for data", active: false };
    case "distributor": return { text: `${a.distributor.cross_posts_7d} cross-posts · ${a.distributor.share_drafts_open} to share`, active: false };
  }
}

const ago = (iso: string | null) => {
  if (!iso) return "never";
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};

export default function AgentsPage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const overview = useQuery({ queryKey: ["agents", session.workspaceId], queryFn: client.agentsOverview,
    refetchInterval: DEMO ? 3_000 : 15_000, staleTime: 0 });
  const [selected, setSelected] = useState<AgentId>("autopilot");

  return (
    <main className="page">
      <div>
        <p className="eyebrow">{t(lang, "ऑटोमेशन", "Automation")}</p>
        <h1 className="title mt-1">{t(lang, "एजेंट और workflow", "Agents & workflow")}</h1>
        <p className="mt-1 max-w-3xl text-sm text-neutral-600">
          {t(lang, "हर AI एजेंट क्या करता है, किससे जुड़ा है, और अभी क्या कर रहा है। किसी भी एजेंट पर क्लिक करें।",
            "Every agent in your studio, how they connect, and what each is doing right now. Click any agent for details.")}
        </p>
      </div>

      <AutopilotCard />

      <section className="card overflow-hidden" aria-labelledby="flow">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[#efe7dc] px-5 py-4">
          <h2 id="flow" className="font-semibold text-ink">{t(lang, "Workflow", "Workflow")}</h2>
          <div className="flex flex-wrap items-center gap-4 text-xs text-neutral-600">
            <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-emerald-500" />Working now</span>
            <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-gold-500" />Needs you</span>
            <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-neutral-300" />Idle</span>
            <span className="flex items-center gap-1.5"><span className="rounded bg-brand-50 px-1 text-[10px] font-semibold text-brand-700">AI</span>Uses your AI model</span>
          </div>
        </div>
        <div className="flex flex-col gap-5 p-5">
          {LANES.map((lane, li) => (
            <div key={lane.title} className="rounded-xl bg-[#fbf8f3] p-4 ring-1 ring-[#efe7dc]">
              <div className="mb-3 flex flex-wrap items-baseline gap-x-3">
                <h3 className="font-display text-lg font-semibold text-ink">{lane.title}</h3>
                <span className="text-xs text-neutral-500">{lane.sub}</span>
                {li === 2 && (
                  <span className="ml-auto rounded-full bg-gold-100 px-2.5 py-0.5 text-[11px] font-medium text-gold-700">
                    ↺ Analyst notes feed the Strategist
                  </span>
                )}
              </div>
              <ol className="flex flex-col items-stretch gap-2 md:flex-row md:items-center">
                {lane.nodes.map((id, i) => (
                  <li key={id} className="flex flex-col items-stretch gap-2 md:flex-1 md:flex-row md:items-center">
                    <Node agent={AGENTS[id]} m={metric(id, overview.data)} selected={selected === id} onClick={() => setSelected(id)} />
                    {i < lane.nodes.length - 1 && (
                      <span aria-hidden className="flex shrink-0 items-center justify-center text-gold-500 md:w-5">
                        <span className="md:hidden">↓</span><span className="hidden md:inline">→</span>
                      </span>
                    )}
                  </li>
                ))}
              </ol>
              {li < LANES.length - 1 && <p aria-hidden className="mt-2 text-center text-gold-500">↓</p>}
            </div>
          ))}
        </div>
        <Detail agent={AGENTS[selected]} m={metric(selected, overview.data)} />
      </section>

      <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
        <Feed overview={overview.data} loading={overview.isLoading} />
        <Architecture />
      </div>
    </main>
  );
}

function Node({ agent, m, selected, onClick }: { agent: AgentInfo; m: ReturnType<typeof metric>; selected: boolean; onClick: () => void }) {
  const dot = m.warn ? "bg-gold-500" : m.active ? "bg-emerald-500 animate-pulse" : "bg-neutral-300";
  return (
    <button type="button" onClick={onClick} aria-pressed={selected}
      className={`group flex min-w-0 flex-1 items-center gap-3 rounded-xl border bg-white p-3 text-left transition hover:shadow-lift ${selected ? "border-brand-500 ring-2 ring-brand-100" : "border-[#e8ddd0]"}`}>
      <span className={`relative flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${agent.id === "reviewer" ? "bg-gold-500 text-ink" : "bg-ink text-gold-400"}`}>
        <Icon name={agent.icon} className="h-5 w-5" />
        <span className={`absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full ring-2 ring-white ${dot}`} />
      </span>
      <span className="min-w-0">
        <span className="flex items-center gap-1.5">
          <span className="truncate text-sm font-semibold text-ink">{agent.name}</span>
          {agent.ai && <span className="rounded bg-brand-50 px-1 text-[10px] font-semibold text-brand-700">AI</span>}
        </span>
        <span className="block truncate text-xs text-neutral-500">{m.text}</span>
      </span>
    </button>
  );
}

function Detail({ agent, m }: { agent: AgentInfo; m: ReturnType<typeof metric> }) {
  return (
    <div className="grid gap-4 border-t border-[#efe7dc] bg-gradient-to-br from-white to-[#fbf6ef] p-5 md:grid-cols-[1.2fr_1fr]" aria-live="polite">
      <div>
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-ink text-gold-400"><Icon name={agent.icon} /></span>
          <div>
            <h3 className="font-display text-xl font-semibold text-ink">{agent.name}</h3>
            <p className="text-sm text-neutral-600">{agent.role} · <span className="text-ink">{m.text}</span></p>
          </div>
        </div>
        <ul className="mt-4 space-y-2 text-sm text-neutral-700">
          {agent.does.map((d) => <li key={d} className="flex gap-2"><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-gold-500" />{d}</li>)}
        </ul>
      </div>
      <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-3 md:grid-cols-1">
        {[["Takes in", agent.input], ["Produces", agent.output], ["Runs", agent.runs]].map(([k, v]) => (
          <div key={k} className="rounded-lg bg-white p-3 ring-1 ring-[#efe7dc]">
            <dt className="eyebrow">{k}</dt>
            <dd className="mt-1 text-ink">{v}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function AutopilotCard() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const ap = useQuery({ queryKey: ["autopilot", session.workspaceId], queryFn: client.autopilot });
  const canEdit = session.workspace.role !== "viewer";
  const save = useMutation({
    mutationFn: (body: Partial<AutopilotSettings>) => client.updateAutopilot(body),
    onSuccess: (d) => {
      qc.setQueryData(["autopilot", session.workspaceId], d);
      qc.invalidateQueries({ queryKey: ["agents"] });
    },
  });
  const runNow = useMutation({ mutationFn: client.runAutopilotNow,
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: ["agents"] }), 1500) });
  const s = ap.data;
  if (!s) return <section className="card p-5 text-sm text-neutral-500">Loading…</section>;
  return (
    <section className="card relative overflow-hidden" aria-labelledby="autopilot">
      <div aria-hidden className="absolute inset-y-0 left-0 w-1.5 bg-gradient-to-b from-gold-400 via-brand-500 to-ink" />
      <div className="flex flex-col gap-5 p-5 pl-7 lg:flex-row lg:items-center">
        <div className="flex flex-1 items-center gap-4">
          <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-ink text-gold-400 shadow-lift"><Icon name="bot" className="h-6 w-6" /></span>
          <div>
            <h2 id="autopilot" className="font-display text-xl font-semibold text-ink">Autopilot</h2>
            <p className="text-sm text-neutral-600">
              {s.enabled ? `On · last check ${ago(s.last_tick_at)}. The agents keep your pipeline full, retry failures and learn from results.`
                : "Off. Turn it on and the agents run the studio for you: new posts when the pipeline runs low, retries, and learning from results."}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Toggle label="Autopilot" checked={s.enabled} disabled={!canEdit || save.isPending} onChange={(v) => save.mutate({ enabled: v })} big />
          <button type="button" className="btn-outline" disabled={!canEdit || runNow.isPending} onClick={() => runNow.mutate()}>
            <Icon name="play" className="h-4 w-4" />{runNow.isSuccess ? "Started" : "Run all agents now"}
          </button>
        </div>
      </div>
      <div className="grid gap-4 border-t border-[#efe7dc] bg-[#fbf8f3] px-5 py-4 pl-7 sm:grid-cols-3">
        <label className="flex items-center justify-between gap-3 text-sm">
          <span><span className="font-medium text-ink">Keep in the pipeline</span><span className="block text-xs text-neutral-500">Posts being made or scheduled</span></span>
          <input type="number" min={1} max={60} className="input w-20 text-center" disabled={!canEdit} defaultValue={s.min_queue}
            onBlur={(e) => { const v = Number(e.target.value); if (v >= 1 && v <= 60 && v !== s.min_queue) save.mutate({ min_queue: v }); }} />
        </label>
        <div className="flex items-center justify-between gap-3 text-sm">
          <span><span className="font-medium text-ink">Retry failed posts</span><span className="block text-xs text-neutral-500">Once, after 10 minutes</span></span>
          <Toggle label="Retry failed posts" checked={s.retry_failed} disabled={!canEdit} onChange={(v) => save.mutate({ retry_failed: v })} />
        </div>
        <div className="flex items-center justify-between gap-3 text-sm">
          <span><span className="font-medium text-ink">Share to my other Pages</span><span className="block text-xs text-neutral-500">Strong Facebook posts, a couple at a time</span></span>
          <Toggle label="Share to my other Pages" checked={s.cross_post} disabled={!canEdit} onChange={(v) => save.mutate({ cross_post: v })} />
        </div>
      </div>
      {save.error && <p className="px-7 pb-3 text-sm text-red-700">{(save.error as Error).message}</p>}
    </section>
  );
}

function Toggle({ label, checked, onChange, disabled, big }: { label: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; big?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={`relative shrink-0 rounded-full transition disabled:opacity-50 ${big ? "h-8 w-14" : "h-6 w-11"} ${checked ? "bg-brand-500" : "bg-neutral-300"}`}>
      <span className={`absolute top-1 rounded-full bg-white shadow transition-all ${big ? "h-6 w-6" : "h-4 w-4"} ${checked ? (big ? "left-7" : "left-6") : "left-1"}`} />
    </button>
  );
}

const AGENT_BADGE: Record<string, string> = {
  autopilot: "bg-ink text-gold-400", clipper: "bg-brand-500 text-white", brain: "bg-gold-500 text-ink", analyst: "bg-gold-100 text-gold-700", distributor: "bg-brand-50 text-brand-700",
  strategist: "bg-violet-100 text-violet-900", creator: "bg-sky-100 text-sky-900", rules: "bg-amber-100 text-amber-900",
  renderer: "bg-sky-100 text-sky-900", reviewer: "bg-gold-500 text-ink", publisher: "bg-emerald-100 text-emerald-900",
  platform: "bg-emerald-600 text-white", system: "bg-neutral-200 text-neutral-800",
};

function Feed({ overview, loading }: { overview?: AgentsOverview; loading: boolean }) {
  return (
    <section className="card p-5" aria-labelledby="feed">
      <div className="flex items-baseline justify-between">
        <h2 id="feed" className="font-semibold text-ink">Live activity</h2>
        <span className="text-xs text-neutral-500">All agents, newest first</span>
      </div>
      {loading ? <p className="mt-4 text-sm text-neutral-500">Loading…</p> : !overview?.feed.length ? (
        <p className="mt-4 text-sm text-neutral-500">No activity yet. Create a brief and start a run, or switch on Autopilot.</p>
      ) : (
        <ol className="mt-4 flex max-h-[520px] flex-col gap-3 overflow-y-auto pr-1">
          {overview.feed.map((e, i) => (
            <li key={`${e.at}-${i}`} className="flex gap-3">
              <span className={`mt-0.5 h-fit shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold capitalize ${AGENT_BADGE[e.agent] ?? AGENT_BADGE.system}`}>
                {e.agent === "reviewer" ? "You" : e.agent}
              </span>
              <div className="min-w-0 text-sm">
                <p className="text-ink">
                  {e.post && <span className="font-medium">“{e.post}”: </span>}
                  <span className={e.post ? "text-neutral-700" : ""}>{e.message}</span>
                </p>
                <p className="text-xs text-neutral-500">{ago(e.at)}</p>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

const LAYERS: { name: string; detail: string; icon: IconName }[] = [
  { name: "Dashboard", detail: "This portal (Next.js). Sign-in, approvals, analytics", icon: "home" },
  { name: "API", detail: "FastAPI: checks every request against your workspace", icon: "link" },
  { name: "Queue & scheduler", detail: "Redis + Celery: runs agents, publishes on time, Autopilot every 30 min", icon: "layers" },
  { name: "Agent workers", detail: "LangGraph agents + your AI model (Claude, ChatGPT, Gemini…)", icon: "bot" },
  { name: "Media pipeline", detail: "Voice, stock clips, music, captions, FFmpeg", icon: "film" },
  { name: "Database & storage", detail: "Postgres (posts, metrics, logs) and media on your server or R2", icon: "gear" },
  { name: "Platform APIs", detail: "Meta Graph API (Facebook, Instagram), YouTube Data API", icon: "globe" },
];

function Architecture() {
  return (
    <section className="card p-5" aria-labelledby="arch">
      <h2 id="arch" className="font-semibold text-ink">System architecture</h2>
      <p className="text-xs text-neutral-500">How the pieces stack, top to bottom</p>
      <ol className="mt-4 flex flex-col">
        {LAYERS.map((l, i) => (
          <li key={l.name} className="flex gap-3">
            <div className="flex flex-col items-center">
              <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-ink text-gold-400"><Icon name={l.icon} className="h-[18px] w-[18px]" /></span>
              {i < LAYERS.length - 1 && <span aria-hidden className="w-px flex-1 bg-gradient-to-b from-gold-400 to-[#e8ddd0]" style={{ minHeight: 14 }} />}
            </div>
            <div className="pb-4">
              <p className="text-sm font-semibold text-ink">{l.name}</p>
              <p className="text-xs text-neutral-600">{l.detail}</p>
            </div>
          </li>
        ))}
      </ol>
      <Link href="/ai" className="text-sm font-medium text-brand-600 hover:underline">Choose the AI model →</Link>
    </section>
  );
}
