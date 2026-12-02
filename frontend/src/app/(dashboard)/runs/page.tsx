"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type AgentRun, type ItemStatus, type Platform, type PublishStatus, type RunItem } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { FORMAT_LABEL } from "@/lib/formats";
import { ActivityToggle } from "@/components/activity-log";
import { useStudioSession } from "@/lib/session";

const STAGES = ["Strategist", "Creator", "Render", "Review", "Publisher"] as const;
type StageState = "done" | "active" | "waiting" | "failed" | "todo";

/** Where an item is in the item graph: creator -> render -> human_review -> publish. */
function stagesFor(item: RunItem): StageState[] {
  const publishFailed = item.publish.some((p) => p.status === "error");
  const map: Record<ItemStatus, StageState[]> = {
    drafting: ["done", "active", "todo", "todo", "todo"],
    rendering: ["done", "done", "active", "todo", "todo"],
    awaiting_approval: ["done", "done", "done", "waiting", "todo"],
    deciding: ["done", "done", "done", "active", "todo"],
    publishing: ["done", "done", "done", "done", "active"],
    done: ["done", "done", "done", "done", publishFailed ? "failed" : "done"],
    rejected: ["done", "done", "done", "failed", "todo"],
    // Without publish errors we don't know which step failed; the badge says so.
    failed: publishFailed ? ["done", "done", "done", "done", "failed"] : ["done", "todo", "todo", "todo", "todo"],
  };
  return map[item.status];
}

const STAGE_STYLE: Record<StageState, string> = {
  done: "bg-emerald-500 text-white",
  active: "bg-blue-600 text-white animate-pulse",
  waiting: "bg-amber-400 text-amber-950",
  failed: "bg-red-600 text-white",
  todo: "bg-neutral-200 text-neutral-500",
};
const STAGE_ICON: Record<StageState, string> = { done: "✓", active: "…", waiting: "!", failed: "✕", todo: "" };

const STATUS_LABEL: Record<ItemStatus, [string, string]> = {
  drafting: ["Writing", "bg-blue-100 text-blue-800"],
  rendering: ["Rendering", "bg-blue-100 text-blue-800"],
  awaiting_approval: ["Needs your review", "bg-amber-100 text-amber-900"],
  deciding: ["Applying decision", "bg-blue-100 text-blue-800"],
  publishing: ["Publishing", "bg-blue-100 text-blue-800"],
  done: ["Done", "bg-emerald-100 text-emerald-800"],
  rejected: ["Rejected", "bg-neutral-200 text-neutral-700"],
  failed: ["Failed", "bg-red-100 text-red-800"],
};

const PLATFORM_LABEL: Record<Platform, string> = { youtube: "YouTube", instagram: "Instagram", facebook: "Facebook" };


const fmt = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "–";

export default function RunsPage() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const canEdit = session.workspace.role !== "viewer";

  const runs = useQuery({
    queryKey: ["runs", session.workspaceId],
    queryFn: client.runs,
    refetchInterval: DEMO ? 1_000 : 10_000,
  });
  const briefs = useQuery({ queryKey: ["briefs", session.workspaceId], queryFn: client.briefs });
  const setup = useQuery({ queryKey: ["setup", session.workspaceId], queryFn: client.setup });
  const missing = setup.data?.steps.filter((s) => !s.optional && !s.done) ?? [];
  const [briefId, setBriefId] = useState<string>("");
  useEffect(() => {
    if (!briefId && briefs.data?.length) setBriefId(briefs.data[0].id);
  }, [briefs.data, briefId]);

  const start = useMutation({
    mutationFn: () => client.startRun(briefId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["runs", session.workspaceId] }),
  });

  return (
    <main className="flex flex-col gap-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Agent runs</h1>
          <p className="text-sm text-neutral-500">
            Each run: the Strategist plans a batch of videos, then each video goes through script, render, your
            review and publishing.
          </p>
        </div>
        {canEdit && briefs.data?.length === 0 && (
          <Link href="/briefs" className="rounded-md bg-neutral-900 px-3 py-1.5 text-sm font-medium text-white">
            Create a channel brief
          </Link>
        )}
        {canEdit && !!briefs.data?.length && (
          <div className="flex items-center gap-2">
            <select value={briefId} onChange={(e) => setBriefId(e.target.value)}
              className="rounded-md border bg-white px-2 py-1.5 text-sm" aria-label="Channel brief">
              {briefs.data?.map((b) => (
                <option key={b.id} value={b.id}>{b.niche}</option>
              ))}
            </select>
            <button onClick={() => start.mutate()} disabled={!briefId || start.isPending}
              className="rounded-md bg-neutral-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">
              {start.isPending ? "Starting…" : "Start run"}
            </button>
          </div>
        )}
      </div>

      {missing.length > 0 && (
        <p className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Setup isn&apos;t finished: {missing.length} {missing.length === 1 ? "step" : "steps"} left
          (next: {missing[0].title.charAt(0).toLowerCase() + missing[0].title.slice(1)}).
          <Link href="/start" className="font-medium underline">Finish setup →</Link>
        </p>
      )}
      {runs.isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
      {runs.error && <p className="text-sm text-red-600">Could not load runs: {String(runs.error)}</p>}
      {runs.data?.length === 0 && (
        <p className="rounded-lg border border-dashed p-8 text-center text-sm text-neutral-500">
          No runs yet. {briefs.data?.length ? "Pick a channel brief and start one." : "Create a channel brief, then start a run from it."}
        </p>
      )}
      {runs.data?.map((run) => <RunCard key={run.id} run={run} />)}
    </main>
  );
}

function RunCard({ run }: { run: AgentRun }) {
  const counts = run.items.reduce<Record<string, number>>((acc, i) => ({ ...acc, [i.status]: (acc[i.status] ?? 0) + 1 }), {});
  return (
    <section className="rounded-xl border bg-white">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-4 py-3">
        <h2 className="font-medium">{run.niche ?? "Run"}</h2>
        <span className="text-xs text-neutral-500">started {fmt(run.created_at)}</span>
        <span className="ml-auto flex flex-wrap gap-2 text-xs">
          {run.status === "planning" ? (
            <span className="animate-pulse rounded-full bg-blue-100 px-2 py-0.5 text-blue-800">Strategist planning…</span>
          ) : (
            Object.entries(counts).map(([status, n]) => {
              const [label, cls] = STATUS_LABEL[status as ItemStatus];
              return <span key={status} className={`rounded-full px-2 py-0.5 ${cls}`}>{n} · {label}</span>;
            })
          )}
        </span>
      </header>
      {run.strategy_notes && (
        <p className="border-b bg-neutral-50 px-4 py-2 text-sm text-neutral-600">
          <span className="font-medium text-neutral-800">Strategist: </span>{run.strategy_notes}
        </p>
      )}
      {run.status === "planning" ? (
        <p className="px-4 py-6 text-sm text-neutral-500">
          Reading recent analytics and choosing topics. Videos appear here once the plan is ready.
        </p>
      ) : (
        <ul className="divide-y">
          {run.items.map((item) => <ItemRow key={item.id} item={item} />)}
        </ul>
      )}
    </section>
  );
}

function ItemRow({ item }: { item: RunItem }) {
  const stages = stagesFor(item);
  const [label, cls] = STATUS_LABEL[item.status];
  return (
    <li className="grid gap-3 px-4 py-3 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded border border-neutral-300 px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-neutral-600">
            {FORMAT_LABEL[item.format ?? "reel"]}
          </span>
          <span className="font-medium">{item.title}</span>
          <span className={`rounded-full px-2 py-0.5 text-xs ${cls}`}>{label}</span>
          {(() => {
            const issues = item.compliance?.issues ?? [];
            const block = issues.filter((i) => i.severity === "block").length;
            const warn = issues.length - block;
            if (block) return <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-800">✕ {block} rule {block === 1 ? "problem" : "problems"}</span>;
            if (warn) return <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-900">! {warn} {warn === 1 ? "warning" : "warnings"}</span>;
            return null;
          })()}
          {item.status === "awaiting_approval" && (
            <Link href="/approvals" className="text-xs font-medium text-blue-700 underline">Review →</Link>
          )}
        </div>
        <p className="mt-0.5 text-xs text-neutral-500">
          {item.platforms.map((p) => PLATFORM_LABEL[p]).join(" · ")} · slot {fmt(item.publish_at)}
        </p>
        {item.publish.length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {item.publish.map((p) => <PublishChip key={p.platform} p={p} />)}
          </div>
        )}
        {item.publish.filter((p) => p.error).map((p) => (
          <p key={p.platform} className="mt-1 text-xs text-red-700">{PLATFORM_LABEL[p.platform]}: {p.error}</p>
        ))}
        <div className="mt-1.5"><ActivityToggle itemId={item.id} /></div>
      </div>
      <ol className="flex items-center" aria-label="Pipeline progress">
        {STAGES.map((stage, i) => (
          <li key={stage} className="flex items-center">
            {i > 0 && <span className={`h-0.5 w-4 sm:w-6 ${stages[i - 1] === "done" ? "bg-emerald-500" : "bg-neutral-200"}`} />}
            <span className="flex flex-col items-center gap-1" title={`${stage}: ${stages[i]}`}>
              <span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${STAGE_STYLE[stages[i]]}`}>
                {STAGE_ICON[stages[i]]}
              </span>
              <span className="w-14 text-center text-[10px] leading-tight text-neutral-500 sm:w-16">{stage}</span>
            </span>
          </li>
        ))}
      </ol>
    </li>
  );
}

function PublishChip({ p }: { p: PublishStatus }) {
  const style: Record<PublishStatus["status"], string> = {
    published: "border-emerald-200 bg-emerald-50 text-emerald-800",
    scheduled: "border-blue-200 bg-blue-50 text-blue-800",
    queued: "border-neutral-200 bg-neutral-50 text-neutral-700",
    pending: "border-neutral-200 bg-neutral-50 text-neutral-700",
    error: "border-red-200 bg-red-50 text-red-800",
  };
  const text =
    p.status === "scheduled" || p.status === "queued" ? `${p.status} ${fmt(p.scheduled_for)}` : p.status;
  const chip = (
    <span className={`rounded border px-1.5 py-0.5 text-xs ${style[p.status]}`} title={p.error ?? undefined}>
      {PLATFORM_LABEL[p.platform]}: {text}
    </span>
  );
  return p.permalink && p.status === "published" ? (
    <a href={p.permalink} target="_blank" rel="noreferrer">{chip}</a>
  ) : (
    chip
  );
}
