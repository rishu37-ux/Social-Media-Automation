"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type Platform, type Playbook } from "@/lib/api";
import { t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

const PLATFORMS: { id: Platform; name: string }[] = [
  { id: "facebook", name: "Facebook" }, { id: "instagram", name: "Instagram" }, { id: "youtube", name: "YouTube" },
];
const SOURCE_NAME: Record<string, string> = { buffer: "Buffer", sprout: "Sprout Social", postfa: "Postfa", emplifi: "Emplifi",
  india: "India 2026 guides", meta_india: "Meta India", ficci: "FICCI-EY", hooks: "Kapwing/Emplifi" };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
// Sequential single-hue ramp (dataviz reference palette, blue 100 -> 700): darker = more people online
const RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
const color = (v: number) => RAMP[Math.min(RAMP.length - 1, Math.max(0, Math.round(((v - 0.05) / 0.95) * (RAMP.length - 1))))];
const hourLabel = (h: number) => `${h % 12 || 12}${h < 12 ? "a" : "p"}`;
const strength = (v: number) => (v >= 0.9 ? "Peak" : v >= 0.7 ? "Strong" : v >= 0.5 ? "Good" : v >= 0.15 ? "Quiet" : "Very quiet");

export default function TimingPage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const briefs = useQuery({ queryKey: ["briefs", session.workspaceId], queryFn: client.briefs });
  const [tz, setTz] = useState<string | null>(null);
  useEffect(() => {
    if (tz || !briefs.data) return;
    setTz(briefs.data[0]?.timezone ?? "Asia/Kolkata");
  }, [briefs.data, tz]);
  const zone = tz ?? "Asia/Kolkata";
  const data = useQuery({ queryKey: ["playbook", session.workspaceId, zone], queryFn: () => client.playbook(zone), enabled: !!tz });
  const [platform, setPlatform] = useState<Platform>("instagram");
  const zones = [...new Set([zone, ...(briefs.data ?? []).map((b) => b.timezone ?? "Asia/Kolkata"), "Asia/Kolkata", "UTC"])];
  const pb = data.data;

  return (
    <main className="page">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">{t(lang, "रिसर्च", "Research")}</p>
          <h1 className="title mt-1">{t(lang, "सबसे अच्छा समय और क्या चलता है", "Best times & what works")}</h1>
          <p className="mt-1 max-w-3xl text-sm text-neutral-600">
            {t(lang, "हर प्लेटफ़ॉर्म पर लोग कब सबसे ज़्यादा होते हैं और क्या देखते हैं। Strategist इसी से योजना बनाता है और हर पोस्ट अपने-आप सबसे अच्छे समय पर लगती है।",
              "When each platform's audience is online and what they watch. The Strategist plans with this, and every post is scheduled into a peak hour automatically.")}
          </p>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-neutral-600">{t(lang, "दर्शकों का time zone", "Audience time zone")}</span>
          <select className="input w-auto" value={zone} onChange={(e) => setTz(e.target.value)}>
            {zones.map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
          </select>
        </label>
      </div>

      <div className="flex gap-1 rounded-xl bg-white p-1 ring-1 ring-[#e8ddd0] sm:w-fit" role="tablist" aria-label="Platform">
        {PLATFORMS.map((p) => (
          <button key={p.id} type="button" role="tab" aria-selected={platform === p.id} onClick={() => setPlatform(p.id)}
            className={`flex-1 rounded-lg px-4 py-2 text-sm font-medium sm:flex-none ${platform === p.id ? "bg-ink text-white" : "text-neutral-600 hover:text-ink"}`}>
            {p.name}
          </button>
        ))}
      </div>

      {!pb ? <p className="text-sm text-neutral-500">Loading…</p> : (
        <>
          <section className="card min-w-0 max-w-full overflow-hidden p-5" aria-labelledby="heat">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="heat" className="font-semibold text-ink">
                {PLATFORMS.find((p) => p.id === platform)!.name}: {t(lang, "कब लोग सबसे ज़्यादा होते हैं", "when the audience is most active")}
              </h2>
              <span className="text-xs text-neutral-500">{t(lang, "दर्शकों के अपने समय में", "In the audience's own local time")} ({zone.replace(/_/g, " ")})</span>
            </div>
            <Heatmap pb={pb} platform={platform} />
            <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-neutral-600">
              <span className="flex items-center gap-1.5">
                Quiet <span className="flex">{RAMP.map((c) => <span key={c} className="h-3 w-4" style={{ background: c }} />)}</span> Peak
              </span>
              {pb.own_hours_local.length > 0 && (
                <span className="flex items-center gap-1.5"><span className="h-3 w-4 rounded-sm ring-2 ring-gold-500" />Your best hours (measured)</span>
              )}
            </div>
            <details className="mt-3 text-xs text-neutral-600">
              <summary className="cursor-pointer">Show as a list</summary>
              <ul className="mt-2 space-y-1">
                {pb.platforms[platform].windows.map((w) => <li key={w.label}>{w.label}: {w.days}, {w.hours} ({strength(w.weight)})</li>)}
              </ul>
            </details>
          </section>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="card p-5" aria-labelledby="windows">
              <h2 id="windows" className="font-semibold text-ink">{t(lang, "सबसे अच्छे समय", "Best windows")}</h2>
              <ol className="mt-3 flex flex-col gap-2">
                {pb.platforms[platform].windows.map((w, i) => (
                  <li key={w.label} className="flex items-center gap-3 rounded-xl bg-[#fbf8f3] p-3 ring-1 ring-[#efe7dc]">
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ink font-display text-sm font-semibold text-gold-400">{i + 1}</span>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-semibold text-ink">{w.hours} <span className="font-normal text-neutral-600">· {w.days}</span></p>
                      <p className="text-xs text-neutral-500">{w.label} · {w.sources.map((s, j) => (
                        <span key={s}>{j > 0 && ", "}<a href={pb.sources[s]?.url} target="_blank" rel="noreferrer" className="underline">{SOURCE_NAME[s] ?? s}</a></span>))}</p>
                    </div>
                    <span className="rounded-full bg-white px-2 py-0.5 text-[11px] font-medium text-ink ring-1 ring-[#e8ddd0]">{strength(w.weight)}</span>
                  </li>
                ))}
              </ol>
              <OwnData pb={pb} />
            </section>

            <section className="card p-5" aria-labelledby="watch">
              <h2 id="watch" className="font-semibold text-ink">{t(lang, "भारत में Reels पर क्या सबसे ज़्यादा देखा जाता है", "What India engages with most on Reels")}</h2>
              <p className="text-xs text-neutral-500">Share of Reels users who engage with each genre · Meta / IPSOS, June 2026</p>
              <ul className="mt-4 flex flex-col gap-2.5">
                {pb.genres_india.map(([g, pct]) => (
                  <li key={g} className="grid grid-cols-[120px_1fr_40px] items-center gap-3 text-sm">
                    <span className="truncate text-ink">{g}</span>
                    <span className="h-2.5 rounded-full bg-neutral-100"><span className="block h-2.5 rounded-full" style={{ width: `${pct}%`, background: "#257de0" }} /></span>
                    <span className="text-right tabular-nums text-ink">{pct}%</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-neutral-500">A Meta-commissioned survey; read it as a direction, not exact market share.</p>
            </section>
          </div>

          <section className="card p-5" aria-labelledby="works">
            <h2 id="works" className="font-semibold text-ink">{t(lang, "क्या काम करता है", "What works")}</h2>
            <div className="mt-3 grid gap-4 md:grid-cols-2">
              <Tips title={PLATFORMS.find((p) => p.id === platform)!.name} items={pb.platforms[platform].content} />
              <Tips title={t(lang, "हर प्लेटफ़ॉर्म पर", "Everywhere")} items={pb.content} />
            </div>
          </section>

          <section className="card p-5" aria-labelledby="how">
            <h2 id="how" className="font-semibold text-ink">{t(lang, "System इसका इस्तेमाल कैसे करता है", "How the agents use this")}</h2>
            <ol className="mt-3 grid gap-3 sm:grid-cols-3">
              {[["Strategist", "Plans topics and formats with these windows and the genre and hook guidance in front of it."],
                ["Scheduler", "Puts every post into the best free peak hour for its platform, at least 3 hours apart, in your audience's time zone."],
                ["Analyst", `Once ${pb.own_data_min_posts}+ of your posts have results, your own best hours take priority over these averages.`]]
                .map(([h, d], i) => (
                  <li key={h} className="rounded-xl bg-[#fbf8f3] p-4 ring-1 ring-[#efe7dc]">
                    <span className="text-xs font-semibold text-gold-600">{i + 1}</span>
                    <p className="font-display text-lg font-semibold text-ink">{h}</p>
                    <p className="text-sm text-neutral-600">{d}</p>
                  </li>
                ))}
            </ol>
          </section>

          <section className="text-xs text-neutral-500" aria-labelledby="sources">
            <h2 id="sources" className="font-semibold text-neutral-700">Sources (reviewed {pb.reviewed})</h2>
            <p className="mt-1">Studies disagree on exact hours, so windows are weighted by how many agree. Treat them as a starting point; your own results matter more.</p>
            <ul className="mt-2 grid gap-1 sm:grid-cols-2">
              {Object.entries(pb.sources).map(([k, s]) => (
                <li key={k}><a href={s.url} target="_blank" rel="noreferrer" className="underline">{s.title}</a></li>
              ))}
            </ul>
          </section>
        </>
      )}
    </main>
  );
}

function Heatmap({ pb, platform }: { pb: Playbook; platform: Platform }) {
  const m = pb.platforms[platform].matrix;
  const own = new Set(pb.own_hours_local);
  return (
    <div className="mt-4 w-full max-w-full overflow-x-auto">
      <table className="w-full min-w-[640px] table-fixed border-separate" style={{ borderSpacing: 2 }} aria-label="Activity by day and hour">
        <thead>
          <tr>
            <th className="w-12" />
            {Array.from({ length: 24 }, (_, h) => (
              <th key={h} scope="col" className="overflow-visible whitespace-nowrap text-left text-[10px] font-normal text-neutral-500">{h % 3 === 0 ? hourLabel(h) : ""}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {m.map((row, d) => (
            <tr key={d}>
              <th scope="row" className="pr-1 text-left text-xs font-medium text-neutral-600">{DAYS[d]}</th>
              {row.map((v, h) => (
                <td key={h} title={`${DAYS[d]} ${hourLabel(h)}: ${strength(v)}${own.has(h) ? " · your best hour" : ""}`}
                  className={`relative h-7 rounded-[4px] ${own.has(h) ? "ring-2 ring-inset ring-gold-500" : ""}`}
                  style={{ background: color(v) }}>
                  <span className="sr-only">{strength(v)}</span>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function OwnData({ pb }: { pb: Playbook }) {
  const n = pb.own_posts_analyzed;
  const need = pb.own_data_min_posts;
  return (
    <div className="mt-4 rounded-xl border border-gold-100 bg-gold-50 p-3 text-sm text-gold-700">
      {pb.own_hours_local.length ? (
        <>Your measured best hours: <b>{pb.own_hours_local.map((h) => `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`).join(", ")}</b> ({n} posts analysed). These now take priority.</>
      ) : (
        <>Your own data: {Math.min(n, need)} of {need} posts measured. After {need}, the Analyst&apos;s best hours for your audience take over.</>
      )}
    </div>
  );
}

function Tips({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      <ul className="mt-2 space-y-2 text-sm text-neutral-700">
        {items.map((x) => <li key={x} className="flex gap-2"><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-gold-500" />{x}</li>)}
      </ul>
    </div>
  );
}
