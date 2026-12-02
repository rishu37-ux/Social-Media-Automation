"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, type Goal, type Platform } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

// Categorical slots 1-3 of the validated reference palette (dataviz skill). Orange and aqua are
// under 3:1 on white, so every line also carries a direct label at its end.
const COLORS: Record<Platform, string> = { youtube: "#257de0", instagram: "#f47230", facebook: "#00b894" };
const LABEL: Record<Platform, string> = { youtube: "YouTube", instagram: "Instagram", facebook: "Facebook" };
const BAR = "#257de0";
const INK_2 = "#737373"; // secondary text: axes, reference line

/** Indian grouping (10,00,000), which is how the goal is usually stated. */
const n = (v: number) => Math.round(v).toLocaleString("en-IN");
const short = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export default function AnalyticsPage() {
  const session = useStudioSession();
  const { data = [] } = useQuery({
    queryKey: ["daily", session.workspaceId],
    queryFn: () => api(session).dailyViews(30),
  });

  // pivot rows -> { day, youtube, instagram, facebook }
  const byDay = new Map<string, Record<string, number | string>>();
  for (const r of data) byDay.set(r.day, { ...(byDay.get(r.day) ?? { day: r.day }), [r.platform]: r.views });
  const rows = [...byDay.values()];
  const last = rows.length - 1;

  return (
    <main className="flex flex-col gap-8 p-4 sm:p-6">
      <Goals />
      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Total views per day, by platform (last 30 days)</h2>
        <div className="h-80 rounded-xl border bg-white p-4">
          <ResponsiveContainer>
            <LineChart data={rows} margin={{ right: 72 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e5e5e5" />
              <XAxis dataKey="day" tickFormatter={short} tick={{ fill: INK_2, fontSize: 12 }} minTickGap={24} />
              <YAxis tickFormatter={n} tick={{ fill: INK_2, fontSize: 12 }} width={64} />
              <Tooltip formatter={(v: number) => n(v)} labelFormatter={short} />
              {/* legend text stays in text ink; the swatch carries the series color */}
              <Legend formatter={(value: string) => <span style={{ color: "#404040" }}>{value}</span>} />
              {(Object.keys(COLORS) as Platform[]).map((p) => (
                <Line key={p} name={LABEL[p]} type="monotone" dataKey={p} stroke={COLORS[p]} dot={false} strokeWidth={2}
                  isAnimationActive={false}
                  label={(props: { index?: number; x?: number; y?: number }) =>
                    props.index === last ? (
                      <text key={p} x={(props.x ?? 0) + 6} y={props.y} dy={4} fontSize={12} fill="#404040">{LABEL[p]}</text>
                    ) : <g key={`${p}-${props.index}`} />} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </section>
    </main>
  );
}

function Goals() {
  const session = useStudioSession();
  const canEdit = session.workspace.role !== "viewer";
  const goals = useQuery({ queryKey: ["goals", session.workspaceId], queryFn: () => api(session).goals() });
  const [adding, setAdding] = useState(false);

  return (
    <section className="flex flex-col gap-3" aria-label="Views goals">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Views goal</h1>
          <p className="text-sm text-neutral-500">
            Track a target such as 10,00,000 views in 30 days, and how many views each remaining day needs.
          </p>
        </div>
        {canEdit && !adding && (
          <button type="button" onClick={() => setAdding(true)}
            className="rounded-md bg-neutral-900 px-3 py-1.5 text-sm font-medium text-white">
            Set a goal
          </button>
        )}
      </div>
      {adding && <GoalForm onDone={() => setAdding(false)} />}
      {goals.isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
      {goals.error && <p className="text-sm text-red-700">Could not load goals: {(goals.error as Error).message}</p>}
      {goals.data?.length === 0 && !adding && (
        <p className="rounded-lg border border-dashed p-8 text-center text-sm text-neutral-500">
          No goal yet.{canEdit ? " Set one to track your 30-day views target." : ""}
        </p>
      )}
      {goals.data?.map((g) => <GoalCard key={g.id} goal={g} canEdit={canEdit} />)}
    </section>
  );
}

const STATUS: Record<Goal["status"], [string, string]> = {
  on_track: ["On track", "bg-emerald-100 text-emerald-900"],
  behind: ["Behind pace", "bg-amber-100 text-amber-900"],
  reached: ["Goal reached", "bg-emerald-600 text-white"],
  missed: ["Ended below target", "bg-red-100 text-red-900"],
  not_started: ["Not started", "bg-neutral-200 text-neutral-800"],
};

function GoalCard({ goal: g, canEdit }: { goal: Goal; canEdit: boolean }) {
  const session = useStudioSession();
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const remove = useMutation({
    mutationFn: () => api(session).deleteGoal(g.id),
    onSuccess: () => {
      qc.setQueryData<Goal[]>(["goals", session.workspaceId], (old) => old?.filter((x) => x.id !== g.id));
      qc.invalidateQueries({ queryKey: ["goals", session.workspaceId] });
    },
  });

  const pct = Math.min(100, (g.views / g.target) * 100);
  const expectedPct = Math.min(100, (g.days_elapsed / g.days) * 100); // where an even pace would be by now
  const [statusLabel, statusCls] = STATUS[g.status];
  const active = g.status === "on_track" || g.status === "behind";

  return (
    <article className="flex flex-col gap-4 rounded-xl border bg-white p-4">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="font-medium">
          {n(g.target)} views on {g.account.display_name} in {g.days} days
        </h2>
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statusCls}`}>{statusLabel}</span>
        <span className="text-xs text-neutral-500">
          {short(g.starts_on)} – {short(g.ends_on)}
        </span>
      </header>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Views so far" value={n(g.views)} sub={`${pct.toFixed(1)}% of ${n(g.target)}`} />
        <Stat label={active ? "Needed per day now" : "Needed per day"} value={n(active ? g.required_per_day : g.target_per_day)}
          sub={active ? `was ${n(g.target_per_day)} at the start` : "for the whole goal"} />
        <Stat label="Days left" value={String(g.days_left)} sub={`day ${g.days_elapsed} of ${g.days}`} />
        <Stat label="At this pace" value={n(g.projected)} sub="projected by the last day" />
      </div>

      <div className="flex flex-col gap-1">
        <div className="relative h-3 rounded-full bg-neutral-100" role="progressbar" aria-valuemin={0}
          aria-valuemax={g.target} aria-valuenow={g.views} aria-label="Views toward the goal">
          <div className="h-3 rounded-full bg-[#257de0]" style={{ width: `${pct}%` }} />
          {active && (
            <div className="absolute -top-1 h-5 w-0.5 bg-neutral-800" style={{ left: `${expectedPct}%` }}
              title="Where an even pace would be today" />
          )}
        </div>
        {active && (
          <p className="text-xs text-neutral-500">
            The black mark is where an even pace ({n(g.target_per_day)} a day) would be today.
          </p>
        )}
      </div>

      {g.daily.length > 0 && (
        <p className="-mb-2 text-xs text-neutral-600">
          Bars: views gained each day. Dashed line: {n(g.target_per_day)} a day, the even pace for this goal.
        </p>
      )}
      {g.daily.length > 0 && (
        <div className="h-56">
          <ResponsiveContainer>
            <BarChart data={g.daily} margin={{ top: 8, right: 8 }} barCategoryGap={2}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e5e5e5" />
              <XAxis dataKey="day" tickFormatter={short} tick={{ fill: INK_2, fontSize: 12 }} minTickGap={16} />
              <YAxis tickFormatter={n} tick={{ fill: INK_2, fontSize: 12 }} width={64} />
              <Tooltip formatter={(v: number) => [n(v), "Views"]} labelFormatter={short} cursor={{ fill: "#f5f5f5" }} />
              <Bar dataKey="views" name="Views" fill={BAR} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
              {/* after the bars so the pace line stays visible over tall days */}
              <ReferenceLine y={g.target_per_day} stroke="#262626" strokeDasharray="4 4" strokeWidth={1.5} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      <footer className="flex flex-wrap items-center gap-3 border-t pt-3 text-xs text-neutral-500">
        <span className="min-w-0 flex-1">
          Counts views on posts published through Social Studio, synced every few hours. Days follow {g.timezone}.
          Facebook decides monetization itself: check the Monetization tab in your Professional Dashboard.
        </span>
        {canEdit && !confirming && (
          <button type="button" onClick={() => setConfirming(true)} className="rounded-md px-2 py-1 text-red-700 hover:bg-red-50">
            Delete goal
          </button>
        )}
        {canEdit && confirming && (
          <span className="flex items-center gap-2" role="alertdialog" aria-label="Delete this goal">
            <span className="text-red-900">Delete this goal?</span>
            <button type="button" onClick={() => remove.mutate()} disabled={remove.isPending}
              className="rounded-md bg-red-700 px-2 py-1 text-white disabled:opacity-50">Delete</button>
            <button type="button" onClick={() => setConfirming(false)} className="rounded-md border px-2 py-1">Cancel</button>
          </span>
        )}
      </footer>
    </article>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="flex flex-col rounded-lg bg-neutral-50 px-3 py-2">
      <span className="text-xs text-neutral-500">{label}</span>
      <span className="text-xl font-semibold tabular-nums">{value}</span>
      <span className="text-xs text-neutral-500">{sub}</span>
    </div>
  );
}

function GoalForm({ onDone }: { onDone: () => void }) {
  const session = useStudioSession();
  const qc = useQueryClient();
  const accounts = useQuery({ queryKey: ["accounts", session.workspaceId], queryFn: () => api(session).accounts() });
  const usable = accounts.data?.filter((a) => a.status === "active") ?? [];
  const firstFacebook = usable.find((a) => a.platform === "facebook") ?? usable[0];
  const today = new Date();
  const localToday = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  const [accountId, setAccountId] = useState<string>("");
  const [target, setTarget] = useState(1_000_000);
  const [startsOn, setStartsOn] = useState(localToday);
  const [days, setDays] = useState(30);
  const chosen = accountId || firstFacebook?.id || "";

  const create = useMutation({
    mutationFn: () => api(session).createGoal({
      social_account_id: chosen, target, starts_on: startsOn, days,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["goals", session.workspaceId] });
      onDone();
    },
  });

  return (
    <form className="grid gap-3 rounded-xl border bg-white p-4 sm:grid-cols-2 lg:grid-cols-4"
      onSubmit={(e) => { e.preventDefault(); if (chosen) create.mutate(); }}>
      <div className="flex flex-col gap-1">
        <label htmlFor="goal-account" className="text-sm font-medium">Account</label>
        <select id="goal-account" className="input" value={chosen} onChange={(e) => setAccountId(e.target.value)}>
          {usable.map((a) => <option key={a.id} value={a.id}>{a.display_name} ({LABEL[a.platform]})</option>)}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor="goal-target" className="text-sm font-medium">Target views</label>
        <input id="goal-target" type="number" min={1000} step={1000} className="input" value={target}
          onChange={(e) => setTarget(Math.max(1000, Number(e.target.value) || 0))} />
        <span className="text-xs text-neutral-500">{n(target)}</span>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor="goal-start" className="text-sm font-medium">Start date</label>
        <input id="goal-start" type="date" className="input" value={startsOn} onChange={(e) => setStartsOn(e.target.value)} />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor="goal-days" className="text-sm font-medium">Days</label>
        <input id="goal-days" type="number" min={7} max={90} className="input" value={days}
          onChange={(e) => setDays(Math.min(90, Math.max(7, Number(e.target.value) || 30)))} />
        <span className="text-xs text-neutral-500">Needs {n(Math.ceil(target / days))} views a day</span>
      </div>
      {create.error && <p className="text-sm text-red-700 sm:col-span-2 lg:col-span-4">{(create.error as Error).message}</p>}
      <div className="flex gap-2 sm:col-span-2 lg:col-span-4">
        <button type="submit" disabled={!chosen || create.isPending}
          className="rounded-md bg-neutral-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">
          {create.isPending ? "Saving…" : "Save goal"}
        </button>
        <button type="button" onClick={onDone} className="rounded-md border px-3 py-2 text-sm">Cancel</button>
      </div>
    </form>
  );
}
