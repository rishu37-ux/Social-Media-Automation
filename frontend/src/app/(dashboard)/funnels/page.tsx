"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Platform, type PlatformOverview, type PlatformPost } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { FORMAT_LABEL } from "@/lib/formats";
import { ActivityToggle } from "@/components/activity-log";
import { useStudioSession } from "@/lib/session";

// Same validated palette slots as the Analytics chart. Orange and aqua are under 3:1 on white,
// so they only fill bars and swatches; every number and label stays in text ink.
const PLATFORMS: { id: Platform; label: string; color: string }[] = [
  { id: "facebook", label: "Facebook", color: "#00b894" },
  { id: "instagram", label: "Instagram", color: "#f47230" },
  { id: "youtube", label: "YouTube", color: "#257de0" },
];
const STORAGE_KEY = "studio:funnel-platform";
const n = (v: number) => Math.round(v).toLocaleString("en-IN");
const short = (iso: string) => new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  .toLocaleDateString(undefined, { day: "numeric", month: "short" });

const STATE_LABEL: Record<PlatformPost["state"], [string, string]> = {
  creating: ["Being created", "bg-blue-100 text-blue-800"],
  review: ["Needs review", "bg-amber-100 text-amber-900"],
  publishing: ["Publishing", "bg-blue-100 text-blue-800"],
  scheduled: ["Scheduled", "bg-blue-100 text-blue-800"],
  published: ["Published", "bg-emerald-100 text-emerald-800"],
  rejected: ["Rejected", "bg-neutral-200 text-neutral-700"],
  failed: ["Failed", "bg-red-100 text-red-800"],
  not_sent: ["Not sent", "bg-red-100 text-red-800"],
};

export default function FunnelsPage() {
  const session = useStudioSession();
  const [platform, setPlatform] = useState<Platform>("facebook");
  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY) as Platform | null;
      if (saved && PLATFORMS.some((x) => x.id === saved)) setPlatform(saved);
    } catch {
      /* storage unavailable: default tab */
    }
  }, []);
  const choose = (p: Platform) => {
    setPlatform(p);
    try {
      localStorage.setItem(STORAGE_KEY, p);
    } catch {
      /* not remembered */
    }
  };
  const data = useQuery({
    queryKey: ["platform", session.workspaceId, platform],
    queryFn: () => api(session).platform(platform, 30),
    refetchInterval: DEMO ? 3_000 : 30_000,
    staleTime: 0, // always refresh when the page opens
  });
  const meta = PLATFORMS.find((x) => x.id === platform)!;

  return (
    <main className="flex flex-col gap-5 p-4 sm:p-6">
      <div>
        <h1 className="text-xl font-semibold">Funnels</h1>
        <p className="text-sm text-neutral-500">
          Each platform separately: how many planned posts were created, approved, scheduled and published in the
          last 30 days, and how they performed.
        </p>
      </div>

      <div role="tablist" aria-label="Platform" className="flex flex-wrap gap-2">
        {PLATFORMS.map((x) => (
          <button key={x.id} role="tab" aria-selected={x.id === platform} onClick={() => choose(x.id)}
            className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm ${x.id === platform ? "border-neutral-900 bg-white font-medium shadow-sm" : "bg-neutral-100 text-neutral-600 hover:bg-white"}`}>
            <span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: x.color }} />
            {x.label}
          </button>
        ))}
      </div>

      {data.isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
      {data.error && <p className="text-sm text-red-700">Could not load: {(data.error as Error).message}</p>}
      {data.data && <Overview d={data.data} color={meta.color} label={meta.label} />}
    </main>
  );
}

function Overview({ d, color, label }: { d: PlatformOverview; color: string; label: string }) {
  const planned = d.funnel[0]?.count ?? 0;
  const [showAll, setShowAll] = useState(false);
  const posts = showAll ? d.posts : d.posts.slice(0, 12);
  return (
    <div className="flex flex-col gap-5">
      <p className="text-sm text-neutral-600">
        {d.accounts.length ? (
          <>Account: <span className="font-medium text-neutral-900">{d.accounts.map((a) => a.display_name).join(", ")}</span></>
        ) : (
          <>No {label} account connected. <Link href="/accounts" className="text-blue-700 underline">Connect one</Link> to publish here.</>
        )}
      </p>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section className="rounded-xl border bg-white p-4" aria-label={`${label} funnel`}>
          <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="font-medium">Funnel (last {d.days} days)</h2>
            <span className="hidden text-xs text-neutral-500 sm:block">% = share of the step above</span>
          </div>
          {planned === 0 ? (
            <p className="py-6 text-center text-sm text-neutral-500">
              Nothing planned for {label} yet. Add {label} to a brief and start a run.
            </p>
          ) : (
            <ol className="flex flex-col gap-2.5">
              {d.funnel.map((s, i) => (
                <li key={s.stage} className="grid grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-3 sm:grid-cols-[6.5rem_minmax(0,1fr)_3rem]">
                  <span className="text-sm text-neutral-700">{s.label}</span>
                  <div className="flex items-center gap-2">
                    <div className="h-7 rounded-r" style={{ width: `${Math.max(1.5, (s.count / planned) * 100)}%`, background: color, opacity: 1 - i * 0.12 }}
                      title={`${s.label}: ${s.count}`} />
                    <span className="text-sm font-semibold tabular-nums">{n(s.count)}</span>
                  </div>
                  <span className="hidden text-right text-xs tabular-nums text-neutral-500 sm:block">
                    {s.rate_from_previous == null ? "" : `${Math.round(s.rate_from_previous * 100)}%`}
                  </span>
                </li>
              ))}
            </ol>
          )}
          <div className="mt-4 flex flex-wrap gap-2 border-t pt-3 text-xs">
            <Chip label="Being created" value={d.now.creating} cls="bg-blue-50 text-blue-900" />
            <Chip label="Needs review" value={d.now.review} cls="bg-amber-50 text-amber-900" href="/approvals" />
            <Chip label="Waiting to publish" value={d.now.waiting_to_publish} cls="bg-blue-50 text-blue-900" />
            <Chip label="Rejected" value={d.now.rejected} cls="bg-neutral-100 text-neutral-700" />
            <Chip label="Failed" value={d.now.failed} cls="bg-red-50 text-red-800" />
          </div>
        </section>

        <section className="grid grid-cols-2 content-start gap-3" aria-label={`${label} totals`}>
          <Stat label="Views" value={n(d.totals.views)} wide />
          <Stat label="Published posts" value={n(d.totals.published_posts)} />
          <Stat label="Likes" value={n(d.totals.likes)} />
          <Stat label="Comments" value={n(d.totals.comments)} />
          <Stat label="Shares" value={n(d.totals.shares)} />
          <div className="col-span-2 rounded-lg bg-white p-3 text-sm ring-1 ring-neutral-200">
            <p className="mb-1 text-xs text-neutral-500">Format mix</p>
            <p>
              {Object.entries(d.formats).sort((a, b) => (b[1] ?? 0) - (a[1] ?? 0))
                .map(([f, c]) => `${FORMAT_LABEL[f as keyof typeof FORMAT_LABEL] ?? f} ${c}`).join(" · ") || "–"}
            </p>
          </div>
        </section>
      </div>

      {d.daily.length > 0 && (
        <section className="rounded-xl border bg-white p-4">
          <h2 className="mb-2 font-medium">{label} views per day</h2>
          <div className="h-52">
            <ResponsiveContainer>
              <BarChart data={d.daily} margin={{ top: 4, right: 8 }} barCategoryGap={2}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e5e5e5" />
                <XAxis dataKey="day" tickFormatter={short} tick={{ fill: "#737373", fontSize: 12 }} minTickGap={20} />
                <YAxis tickFormatter={n} tick={{ fill: "#737373", fontSize: 12 }} width={64} />
                <Tooltip formatter={(v: number) => [n(v), "Views"]} labelFormatter={short} cursor={{ fill: "#f5f5f5" }} />
                <Bar dataKey="views" fill={color} radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="rounded-xl border bg-white p-4">
          <h2 className="mb-2 font-medium">Top posts</h2>
          {d.top_posts.length === 0 && <p className="text-sm text-neutral-500">No views recorded yet.</p>}
          <ol className="flex flex-col divide-y">
            {d.top_posts.map((x, i) => (
              <li key={x.id} className="flex items-center gap-2 py-2 text-sm">
                <span className="w-5 tabular-nums text-neutral-400">{i + 1}</span>
                <FormatTag f={x.format} />
                <span className="min-w-0 flex-1 truncate">
                  {x.permalink ? <a href={x.permalink} target="_blank" rel="noreferrer" className="hover:underline">{x.title}</a> : x.title}
                </span>
                <span className="tabular-nums font-medium">{n(x.views)}</span>
              </li>
            ))}
          </ol>
        </section>

        <section className="rounded-xl border bg-white p-4">
          <h2 className="mb-2 font-medium">All {label} posts ({d.posts.length})</h2>
          <ul className="flex flex-col divide-y">
            {posts.map((x) => {
              const [stateLabel, cls] = STATE_LABEL[x.state];
              return (
                <li key={x.id} className="flex flex-col gap-0.5 py-2 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <FormatTag f={x.format} />
                    <span className="min-w-0 flex-1 truncate">{x.title}</span>
                    <span className={`rounded-full px-2 py-0.5 text-xs ${cls}`}>{stateLabel}</span>
                  </div>
                  <span className="text-xs text-neutral-500">
                    planned {short(x.planned_at)}
                    {x.scheduled_for && ` · slot ${short(x.scheduled_for)}`}
                    {x.views > 0 && ` · ${n(x.views)} views`}
                    {x.permalink && <> · <a href={x.permalink} target="_blank" rel="noreferrer" className="underline">open</a></>}
                  </span>
                  {x.error && <span className="text-xs text-red-700">{x.error}</span>}
                  <ActivityToggle itemId={x.id} />
                </li>
              );
            })}
          </ul>
          {d.posts.length > 12 && (
            <button type="button" onClick={() => setShowAll((v) => !v)} className="mt-2 text-sm text-blue-700 underline">
              {showAll ? "Show fewer" : `Show all ${d.posts.length}`}
            </button>
          )}
        </section>
      </div>
    </div>
  );
}

function Chip({ label, value, cls, href }: { label: string; value: number; cls: string; href?: string }) {
  const body = <span className={`rounded-full px-2.5 py-1 ${cls}`}>{label}: <b className="tabular-nums">{value}</b></span>;
  return href && value > 0 ? <Link href={href}>{body}</Link> : body;
}

function Stat({ label, value, wide }: { label: string; value: string; wide?: boolean }) {
  return (
    <div className={`flex flex-col rounded-lg bg-white px-3 py-2 ring-1 ring-neutral-200 ${wide ? "col-span-2" : ""}`}>
      <span className="text-xs text-neutral-500">{label}</span>
      <span className={`font-semibold tabular-nums ${wide ? "text-2xl" : "text-lg"}`}>{value}</span>
    </div>
  );
}

function FormatTag({ f }: { f: PlatformPost["format"] }) {
  return (
    <span className="rounded border border-neutral-300 px-1 py-px text-[10px] font-medium uppercase tracking-wide text-neutral-600">
      {FORMAT_LABEL[f] ?? f}
    </span>
  );
}
