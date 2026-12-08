"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo, useState } from "react";
import { api, type CalendarEntry } from "@/lib/api";
import { FORMAT_LABEL } from "@/lib/formats";
import { type Lang, t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

const DAY_MS = 86_400_000;
const PLATFORM: Record<string, string> = { facebook: "Facebook", instagram: "Instagram", youtube: "YouTube" };
const STATUS: Record<CalendarEntry["status"], { label: [string, string]; cls: string }> = {
  awaiting_approval: { label: ["मंज़ूरी बाक़ी", "Needs approval"], cls: "border-gold-400 bg-gold-50 text-gold-700" },
  pending: { label: ["तैयार हो रही", "Preparing"], cls: "border-neutral-200 bg-white text-neutral-700" },
  queued: { label: ["तय समय पर जाएगी", "Queued"], cls: "border-sky-200 bg-sky-50 text-sky-800" },
  publishing: { label: ["जा रही है", "Publishing"], cls: "border-sky-200 bg-sky-50 text-sky-800" },
  scheduled: { label: ["Scheduled", "Scheduled"], cls: "border-sky-200 bg-sky-50 text-sky-800" },
  published: { label: ["Published", "Published"], cls: "border-emerald-200 bg-emerald-50 text-emerald-800" },
  error: { label: ["Fail हुई", "Failed"], cls: "border-brand-100 bg-brand-50 text-brand-700" },
};

/** Monday 00:00 local time of the week containing `d`. */
function weekStart(d: Date) {
  const s = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  s.setDate(s.getDate() - ((s.getDay() + 6) % 7));
  return s;
}

/** ISO time with the browser's own offset, e.g. 2026-12-07T00:00:00+05:30 (the API needs a time zone). */
function isoLocal(d: Date) {
  const off = -d.getTimezoneOffset(), sign = off >= 0 ? "+" : "-", a = Math.abs(off);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T00:00:00${sign}${p(Math.floor(a / 60))}:${p(a % 60)}`;
}

export default function CalendarPage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const [start, setStart] = useState(() => weekStart(new Date()));
  const startIso = isoLocal(start);
  const cal = useQuery({ queryKey: ["calendar", session.workspaceId, startIso], queryFn: () => client.calendar(startIso, 7),
    refetchInterval: 60_000 });

  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)), [start]);
  const byDay = useMemo(() => {
    const out: CalendarEntry[][] = days.map(() => []);
    for (const e of cal.data?.entries ?? []) {
      const i = Math.floor((Date.parse(e.at) - start.getTime()) / DAY_MS);
      if (i >= 0 && i < 7) out[i].push(e);
    }
    return out;
  }, [cal.data, days, start]);
  const total = cal.data?.entries.length ?? 0;
  const waiting = cal.data?.entries.filter((e) => e.status === "awaiting_approval").length ?? 0;
  const today = new Date().toDateString();
  const move = (weeks: number) => setStart((s) => new Date(s.getFullYear(), s.getMonth(), s.getDate() + weeks * 7));
  const fmtDay = (d: Date) => d.toLocaleDateString(lang === "hi" ? "hi-IN" : "en-GB", { weekday: "short", day: "numeric", month: "short" });

  return (
    <main className="page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">{t(lang, "देखें", "Insights")}</p>
          <h1 className="title mt-1">{t(lang, "कंटेंट कैलेंडर", "Content calendar")}</h1>
          <p className="mt-1 text-sm text-neutral-600">
            {t(lang, `इस हफ़्ते ${total} पोस्टें` + (waiting ? `, ${waiting} आपकी मंज़ूरी का इंतज़ार कर रही हैं` : ""),
              `${total} posts this week` + (waiting ? `, ${waiting} waiting for your approval` : ""))}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" className="btn-outline" onClick={() => move(-1)} aria-label={t(lang, "पिछला हफ़्ता", "Previous week")}>←</button>
          <button type="button" className="btn-outline" onClick={() => setStart(weekStart(new Date()))}>{t(lang, "यह हफ़्ता", "This week")}</button>
          <button type="button" className="btn-outline" onClick={() => move(1)} aria-label={t(lang, "अगला हफ़्ता", "Next week")}>→</button>
        </div>
      </div>
      <p className="text-sm font-medium text-ink">{fmtDay(days[0])} – {fmtDay(days[6])}</p>
      {cal.isError && <p className="card p-4 text-sm text-brand-700">{(cal.error as Error).message}</p>}

      <div className="grid gap-3 md:grid-cols-7">
        {days.map((d, i) => (
          <section key={d.toISOString()} className={`card flex flex-col gap-2 p-3 md:min-h-[8rem] ${d.toDateString() === today ? "ring-2 ring-gold-400" : ""}`}
            aria-label={fmtDay(d)}>
            <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">{fmtDay(d)}</p>
            {cal.isLoading && <span className="h-10 animate-pulse rounded bg-neutral-100" />}
            {byDay[i].map((e) => <Entry key={e.id} e={e} lang={lang} />)}
            {!cal.isLoading && !byDay[i].length && <p className="text-xs text-neutral-400">—</p>}
          </section>
        ))}
      </div>
      <p className="text-xs text-neutral-500">
        {t(lang, "मंज़ूरी बाक़ी वाली पोस्टें उनके सुझाए गए समय पर दिखती हैं; approve करने पर वो अपने आप schedule हो जाती हैं।",
          "Posts that need approval show at their suggested time; once you approve them they are scheduled automatically.")}
      </p>
    </main>
  );
}

function Entry({ e, lang }: { e: CalendarEntry; lang: Lang }) {
  const s = STATUS[e.status] ?? STATUS.pending;
  const time = new Date(e.at).toLocaleTimeString(lang === "hi" ? "hi-IN" : "en-GB", { hour: "2-digit", minute: "2-digit" });
  const body = (
    <>
      <span className="flex items-center justify-between gap-1 text-[11px] font-semibold">
        <span>{time}</span><span>{e.platform ? PLATFORM[e.platform] : FORMAT_LABEL[e.format]}</span>
      </span>
      <span className="line-clamp-2 text-xs text-ink">{e.title}</span>
      <span className="text-[10px] uppercase tracking-wide opacity-80">{t(lang, ...s.label)}{e.platform ? ` · ${FORMAT_LABEL[e.format]}` : ""}</span>
    </>
  );
  const cls = `flex flex-col gap-0.5 rounded-lg border px-2 py-1.5 transition hover:shadow-sm ${s.cls}`;
  if (e.status === "awaiting_approval") return <Link href="/approvals" className={cls}>{body}</Link>;
  if (e.permalink) return <a href={e.permalink} target="_blank" rel="noreferrer" className={cls}>{body}</a>;
  return <Link href="/runs" className={cls}>{body}</Link>;
}
