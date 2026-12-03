"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Icon, type IconName } from "@/components/icons";
import { label, NAV_GROUPS } from "@/components/nav";
import { api, type Goal, type Platform, type PlatformOverview, type PlatformPost } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { FORMAT_LABEL } from "@/lib/formats";
import { type Lang, t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

// Categorical slots 1-3 of the validated dataviz palette, fixed per platform everywhere in the app.
// Orange and aqua are under 3:1 on white: they only fill marks; numbers and names stay in text ink.
const PLATFORMS: { id: Platform; name: string; color: string }[] = [
  { id: "facebook", name: "Facebook", color: "#00b894" },
  { id: "instagram", name: "Instagram", color: "#f47230" },
  { id: "youtube", name: "YouTube", color: "#257de0" },
];
const INK_2 = "#737373";
const n = (v: number) => Math.round(v).toLocaleString("en-IN");
const compact = (v: number) =>
  v >= 1e7 ? `${(v / 1e7).toFixed(1)} Cr` : v >= 1e5 ? `${(v / 1e5).toFixed(1)} L` : v >= 1e3 ? `${(v / 1e3).toFixed(1)}K` : n(v);
const short = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export default function OverviewPage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const refetchInterval = DEMO ? 4_000 : 60_000;

  const platforms = useQueries({
    queries: PLATFORMS.map((p) => ({
      queryKey: ["platform", session.workspaceId, p.id],
      queryFn: () => client.platform(p.id, 30),
      refetchInterval,
    })),
  });
  const daily = useQuery({ queryKey: ["daily", session.workspaceId], queryFn: () => client.dailyViews(30), refetchInterval });
  const goals = useQuery({ queryKey: ["goals", session.workspaceId], queryFn: client.goals });
  const setup = useQuery({ queryKey: ["setup", session.workspaceId], queryFn: client.setup });

  const data = platforms.map((q) => q.data).filter((d): d is PlatformOverview => !!d);
  const sum = (f: (d: PlatformOverview) => number) => data.reduce((a, d) => a + f(d), 0);
  const views = sum((d) => d.totals.views);
  const engagement = sum((d) => d.totals.likes + d.totals.comments + d.totals.shares);
  const published = sum((d) => d.totals.published_posts);
  const now = {
    creating: sum((d) => d.now.creating), review: sum((d) => d.now.review),
    waiting: sum((d) => d.now.waiting_to_publish), failed: sum((d) => d.now.failed),
  };

  // Last 7 days vs the 7 before, from the daily series
  const byDay = new Map<string, Record<string, number | string>>();
  for (const r of daily.data ?? []) byDay.set(r.day, { ...(byDay.get(r.day) ?? { day: r.day }), [r.platform]: r.views });
  const rows = [...byDay.values()].sort((a, b) => String(a.day).localeCompare(String(b.day)));
  const dayTotal = (r: Record<string, number | string>) => PLATFORMS.reduce((a, p) => a + Number(r[p.id] ?? 0), 0);
  const last7 = rows.slice(-7).reduce((a, r) => a + dayTotal(r), 0);
  const prev7 = rows.slice(-14, -7).reduce((a, r) => a + dayTotal(r), 0);
  const change = prev7 > 0 ? (last7 - prev7) / prev7 : null;

  const steps = setup.data?.steps.filter((s) => !s.optional) ?? [];
  const stepsLeft = steps.filter((s) => !s.done).length;
  const goal = goals.data?.[0];
  const top = data.flatMap((d) => d.top_posts.map((p) => ({ ...p, platform: d.platform })))
    .sort((a, b) => b.views - a.views).slice(0, 6);
  const loading = platforms.some((q) => q.isLoading);

  return (
    <main className="page">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">{t(lang, "पिछले 30 दिन", "Last 30 days")}</p>
          <h1 className="title mt-1">
            {t(lang, "आपका dashboard", "Your dashboard")}
          </h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/approvals" className="btn-outline">
            <Icon name="check" className="h-4 w-4" />
            {t(lang, "मंज़ूरी", "Approvals")}
            {now.review > 0 && <span className="rounded-full bg-amber-100 px-1.5 text-xs font-semibold text-amber-900">{now.review}</span>}
          </Link>
          <Link href="/briefs" className="btn-primary">
            <Icon name="play" className="h-4 w-4" />{t(lang, "नई पोस्टें बनाएँ", "Make new posts")}
          </Link>
        </div>
      </div>

      {stepsLeft > 0 && (
        <Link href="/start" className="card flex items-center gap-4 border-brand-100 bg-gradient-to-r from-brand-50 to-white p-4 transition hover:shadow-lift">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-500 text-white"><Icon name="rocket" /></span>
          <span className="flex-1">
            <span className="block font-medium text-ink">{t(lang, `सेटअप के ${stepsLeft} कदम बाकी हैं`, `${stepsLeft} setup steps left`)}</span>
            <span className="text-sm text-neutral-600">{t(lang, "आसान गाइड से पूरा करें, एक बार में एक कदम।", "Finish them with the step-by-step guide.")}</span>
          </span>
          <Icon name="arrow" className="h-5 w-5 text-brand-600" />
        </Link>
      )}

      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label={t(lang, "मुख्य आँकड़े", "Key numbers")}>
        <Kpi icon="eye" label={t(lang, "कुल views", "Total views")} value={loading ? "…" : compact(views)} title={n(views)}
          note={change === null ? t(lang, "पिछले हफ़्ते से तुलना नहीं", "No previous week yet")
            : <Delta lang={lang} change={change} />} />
        <Kpi icon="heart" label={t(lang, "लाइक, कमेंट, शेयर", "Engagement")} value={loading ? "…" : compact(engagement)} title={n(engagement)}
          note={views ? t(lang, `${((engagement / views) * 100).toFixed(1)}% views पर`, `${((engagement / views) * 100).toFixed(1)}% of views`) : "—"} />
        <Kpi icon="send" label={t(lang, "छपी पोस्टें", "Posts published")} value={loading ? "…" : n(published)}
          note={t(lang, `${now.waiting} लाइन में`, `${now.waiting} queued`)} />
        <GoalKpi lang={lang} goal={goal} />
      </section>

      <section className="grid gap-4 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="font-semibold text-ink">{t(lang, "रोज़ के views", "Views per day")}</h2>
            <span className="text-xs text-neutral-500">{t(lang, "प्लेटफ़ॉर्म के हिसाब से", "By platform")}</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-4 text-xs text-neutral-600" aria-hidden>
            {PLATFORMS.map((p) => (
              <span key={p.id} className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded" style={{ background: p.color }} />{p.name}</span>
            ))}
          </div>
          <div className="relative mt-3 h-64">
            {!daily.isLoading && rows.every((r) => dayTotal(r) === 0) && (
              <div className="absolute inset-0 z-10 flex flex-col items-center justify-center text-center">
                <p className="font-medium text-ink">{t(lang, "अभी कोई views नहीं", "No views yet")}</p>
                <p className="mt-1 max-w-xs text-sm text-neutral-500">
                  {t(lang, "पोस्टें छपने के बाद यहाँ रोज़ के views दिखेंगे।", "Daily views appear here once your posts are published.")}
                </p>
              </div>
            )}
            <ResponsiveContainer>
              <LineChart data={rows} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="#eceef3" />
                <XAxis dataKey="day" tickFormatter={short} tick={{ fill: INK_2, fontSize: 11 }} minTickGap={28} axisLine={false} tickLine={false} />
                <YAxis tickFormatter={compact} tick={{ fill: INK_2, fontSize: 11 }} width={44} axisLine={false} tickLine={false} />
                <Tooltip formatter={(v: number, name: string) => [n(v), name]} labelFormatter={(l: string) => short(l)}
                  contentStyle={{ borderRadius: 12, border: "1px solid #e5e7eb", fontSize: 12 }} cursor={{ stroke: "#c7cbd6" }} />
                {PLATFORMS.map((p) => (
                  <Line key={p.id} name={p.name} type="monotone" dataKey={p.id} stroke={p.color} strokeWidth={2} dot={false}
                    activeDot={{ r: 4, stroke: "#fff", strokeWidth: 2 }} isAnimationActive={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <details className="mt-2 text-xs text-neutral-500">
            <summary className="cursor-pointer">{t(lang, "तालिका में देखें", "Show as table")}</summary>
            <div className="mt-2 max-h-48 overflow-auto">
              <table className="w-full text-left tabular-nums">
                <thead><tr><th className="py-1">{t(lang, "दिन", "Day")}</th>{PLATFORMS.map((p) => <th key={p.id}>{p.name}</th>)}</tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={String(r.day)} className="border-t"><td className="py-1">{short(String(r.day))}</td>
                    {PLATFORMS.map((p) => <td key={p.id}>{n(Number(r[p.id] ?? 0))}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
          </details>
        </div>

        <div className="card flex flex-col p-5">
          <h2 className="font-semibold text-ink">{t(lang, "किस प्लेटफ़ॉर्म से views", "Views by platform")}</h2>
          <ul className="mt-4 flex flex-col gap-4">
            {PLATFORMS.map((p) => {
              const v = data.find((d) => d.platform === p.id)?.totals.views ?? 0;
              const share = views ? v / views : 0;
              return (
                <li key={p.id}>
                  <div className="flex items-baseline justify-between text-sm">
                    <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} />{p.name}</span>
                    <span className="tabular-nums text-neutral-900">{compact(v)} <span className="text-neutral-500">· {Math.round(share * 100)}%</span></span>
                  </div>
                  <div className="mt-1.5 h-2 rounded-full bg-neutral-100">
                    <div className="h-2 rounded-full" style={{ width: `${Math.max(share * 100, v ? 2 : 0)}%`, background: p.color }} />
                  </div>
                </li>
              );
            })}
          </ul>
          <div className="mt-auto pt-5">
            <p className="eyebrow">{t(lang, "एजेंट अभी", "Agents right now")}</p>
            <div className="mt-2 grid grid-cols-2 gap-2 text-sm">
              <NowTile href="/runs" label={t(lang, "बन रही हैं", "Being made")} value={now.creating} />
              <NowTile href="/approvals" label={t(lang, "आपकी मंज़ूरी", "Need review")} value={now.review} warn={now.review > 0} />
              <NowTile href="/funnels" label={t(lang, "छपने की लाइन", "Queued")} value={now.waiting} />
              <NowTile href="/funnels" label={t(lang, "गड़बड़ी", "Failed")} value={now.failed} bad={now.failed > 0} />
            </div>
          </div>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-3" aria-label={t(lang, "प्लेटफ़ॉर्म", "Platforms")}>
        {PLATFORMS.map((p) => <PlatformCard key={p.id} lang={lang} meta={p} data={data.find((d) => d.platform === p.id)} />)}
      </section>

      <section className="card overflow-hidden">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 className="font-semibold text-ink">{t(lang, "सबसे अच्छी पोस्टें", "Top posts")}</h2>
          <Link href="/funnels" className="text-sm font-medium text-brand-600 hover:underline">{t(lang, "सब देखें", "See all")} →</Link>
        </div>
        {top.length === 0 ? (
          <p className="px-5 py-6 text-sm text-neutral-500">{t(lang, "अभी कोई पोस्ट नहीं छपी।", "Nothing published yet.")}</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="bg-neutral-50 text-left text-xs text-neutral-500">
                <tr>
                  <th className="px-5 py-2 font-medium">{t(lang, "पोस्ट", "Post")}</th>
                  <th className="px-3 py-2 font-medium">{t(lang, "प्लेटफ़ॉर्म", "Platform")}</th>
                  <th className="px-3 py-2 text-right font-medium">Views</th>
                  <th className="px-5 py-2 text-right font-medium">{t(lang, "लाइक", "Likes")}</th>
                </tr>
              </thead>
              <tbody>
                {top.map((post) => <TopRow key={`${post.platform}-${post.id}`} post={post} platform={post.platform} />)}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="everything">
        <h2 id="everything" className="font-semibold text-ink">{t(lang, "सब कुछ एक जगह", "Everything in one place")}</h2>
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {NAV_GROUPS.flatMap((g) => g.links).filter((l) => l.href !== "/overview").map((l) => (
            <Link key={l.href} href={l.href} className="card group flex items-center gap-3 p-4 transition hover:-translate-y-0.5 hover:shadow-lift">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-600 group-hover:bg-brand-500 group-hover:text-white">
                <Icon name={l.icon} />
              </span>
              <span className="min-w-0">
                <span className="block truncate font-medium text-ink">{label(lang, l)}</span>
                <span className="block truncate text-xs text-neutral-500">{t(lang, ...l.desc)}</span>
              </span>
            </Link>
          ))}
        </div>
      </section>
    </main>
  );
}

function Kpi({ icon, label, value, note, title }: { icon: IconName; label: string; value: string; note: React.ReactNode; title?: string }) {
  return (
    <div className="card p-4 sm:p-5">
      <div className="flex items-center gap-2 text-sm text-neutral-500">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-neutral-100 text-neutral-600"><Icon name={icon} className="h-4 w-4" /></span>
        {label}
      </div>
      <p className="mt-3 text-2xl font-semibold tabular-nums tracking-tight text-ink sm:text-3xl" title={title}>{value}</p>
      <p className="mt-1 text-xs text-neutral-500">{note}</p>
    </div>
  );
}

function Delta({ lang, change }: { lang: Lang; change: number }) {
  const up = change >= 0;
  return (
    <span className={up ? "text-emerald-700" : "text-red-700"}>
      {up ? "▲" : "▼"} {Math.abs(change * 100).toFixed(0)}%{" "}
      <span className="text-neutral-500">{t(lang, "पिछले 7 दिन बनाम उससे पहले", "last 7 days vs the 7 before")}</span>
    </span>
  );
}

const GOAL_STATUS: Record<Goal["status"], [string, string, string]> = {
  not_started: ["शुरू नहीं हुआ", "Not started", "bg-neutral-100 text-neutral-700"],
  on_track: ["सही रास्ते पर", "On track", "bg-emerald-100 text-emerald-800"],
  behind: ["पीछे", "Behind", "bg-amber-100 text-amber-900"],
  reached: ["पूरा हुआ ✓", "Reached ✓", "bg-emerald-100 text-emerald-800"],
  missed: ["छूट गया", "Missed", "bg-red-100 text-red-800"],
};

function GoalKpi({ lang, goal }: { lang: Lang; goal?: Goal }) {
  if (!goal)
    return (
      <Link href="/analytics" className="card flex flex-col justify-between p-4 transition hover:shadow-lift sm:p-5">
        <span className="flex items-center gap-2 text-sm text-neutral-500">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-neutral-100"><Icon name="target" className="h-4 w-4" /></span>
          {t(lang, "Views लक्ष्य", "Views goal")}
        </span>
        <span className="mt-3 text-sm font-medium text-brand-600">{t(lang, "लक्ष्य रखें →", "Set a goal →")}</span>
      </Link>
    );
  const pct = Math.min(goal.views / goal.target, 1);
  const [hi, en, cls] = GOAL_STATUS[goal.status];
  return (
    <Link href="/analytics" className="card p-4 transition hover:shadow-lift sm:p-5">
      <div className="flex items-center justify-between gap-2 text-sm text-neutral-500">
        <span className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-neutral-100 text-neutral-600"><Icon name="target" className="h-4 w-4" /></span>
          {t(lang, "लक्ष्य", "Goal")}
        </span>
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${cls}`}>{t(lang, hi, en)}</span>
      </div>
      <p className="mt-3 text-2xl font-semibold tabular-nums tracking-tight text-ink sm:text-3xl">{Math.round(pct * 100)}%</p>
      <div className="mt-2 h-1.5 rounded-full bg-neutral-100" role="progressbar" aria-valuenow={Math.round(pct * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-1.5 rounded-full bg-brand-500" style={{ width: `${pct * 100}%` }} />
      </div>
      <p className="mt-1.5 text-xs text-neutral-500">{compact(goal.views)} / {compact(goal.target)} · {goal.account.display_name}</p>
    </Link>
  );
}

function NowTile({ href, label, value, warn, bad }: { href: string; label: string; value: number; warn?: boolean; bad?: boolean }) {
  return (
    <Link href={href} className={`rounded-xl border px-3 py-2 transition hover:border-neutral-300 ${bad ? "border-red-200 bg-red-50" : warn ? "border-amber-200 bg-amber-50" : "border-neutral-200 bg-neutral-50"}`}>
      <span className="block text-lg font-semibold tabular-nums text-ink">{value}</span>
      <span className="block text-xs text-neutral-600">{label}</span>
    </Link>
  );
}

function PlatformCard({ lang, meta, data }: { lang: Lang; meta: (typeof PLATFORMS)[number]; data?: PlatformOverview }) {
  const connected = data?.accounts.some((a) => a.status === "active");
  const max = Math.max(...(data?.funnel.map((f) => f.count) ?? [0]), 1);
  const openFunnel = () => {
    try {
      localStorage.setItem("studio:funnel-platform", meta.id);
    } catch {
      /* the funnel page opens on its default tab */
    }
  };
  return (
    <div className="card flex flex-col p-5">
      <div className="flex items-center gap-2.5">
        <span className="h-8 w-8 rounded-lg" style={{ background: meta.color }} aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-ink">{meta.name}</p>
          <p className="truncate text-xs text-neutral-500">
            {connected ? data!.accounts.map((a) => a.display_name).join(", ") : t(lang, "जुड़ा नहीं है", "Not connected")}
          </p>
        </div>
      </div>
      {data ? (
        <>
          <div className="mt-4 grid grid-cols-3 gap-2 text-center">
            {[[t(lang, "Views", "Views"), compact(data.totals.views)], [t(lang, "पोस्ट", "Posts"), n(data.totals.published_posts)],
              [t(lang, "लाइक", "Likes"), compact(data.totals.likes)]].map(([k, v]) => (
              <div key={k} className="rounded-lg bg-neutral-50 py-2">
                <p className="text-base font-semibold tabular-nums text-ink">{v}</p>
                <p className="text-[11px] text-neutral-500">{k}</p>
              </div>
            ))}
          </div>
          <ul className="mt-4 flex flex-col gap-1.5" aria-label={t(lang, "फ़नल", "Funnel")}>
            {data.funnel.map((f) => (
              <li key={f.stage} className="grid grid-cols-[84px_1fr_32px] items-center gap-2 text-xs">
                <span className="truncate text-neutral-600">{f.label}</span>
                <span className="h-2 rounded-full bg-neutral-100">
                  <span className="block h-2 rounded-full" style={{ width: `${(f.count / max) * 100}%`, background: meta.color, minWidth: f.count ? 4 : 0 }} />
                </span>
                <span className="text-right tabular-nums text-neutral-900">{f.count}</span>
              </li>
            ))}
          </ul>
        </>
      ) : <p className="mt-4 text-sm text-neutral-500">{t(lang, "लोड हो रहा है…", "Loading…")}</p>}
      <Link href={connected ? "/funnels" : "/start"} onClick={openFunnel} className="mt-4 text-sm font-medium text-brand-600 hover:underline">
        {connected ? t(lang, "पूरा फ़नल देखें →", "Open funnel →") : t(lang, "जोड़ें →", "Connect →")}
      </Link>
    </div>
  );
}

function TopRow({ post, platform }: { post: PlatformPost; platform: Platform }) {
  const meta = PLATFORMS.find((p) => p.id === platform)!;
  return (
    <tr className="border-t border-neutral-100">
      <td className="px-5 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <span className="block max-w-[200px] truncate font-medium text-ink sm:max-w-[420px]">
            {post.permalink ? <a href={post.permalink} target="_blank" rel="noreferrer" className="hover:underline">{post.title}</a> : post.title}
          </span>
          <span className="shrink-0 rounded bg-neutral-100 px-1.5 py-0.5 text-[11px] text-neutral-600">{FORMAT_LABEL[post.format]}</span>
        </div>
      </td>
      <td className="whitespace-nowrap px-3 py-2.5">
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: meta.color }} />{meta.name}</span>
      </td>
      <td className="px-3 py-2.5 text-right tabular-nums">{n(post.views)}</td>
      <td className="px-5 py-2.5 text-right tabular-nums">{n(post.likes)}</td>
    </tr>
  );
}
