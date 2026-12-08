"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApprovalItem, type Decision, type Platform, type RulesReport } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { FORMAT_LABEL } from "@/lib/formats";
import { ActivityToggle } from "@/components/activity-log";
import { useStudioSession } from "@/lib/session";

export default function ApprovalsPage() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["approvals", session.workspaceId], queryFn: client.approvals, refetchInterval: DEMO ? 2_000 : 15_000 });
  const decide = useMutation({
    mutationFn: ({ id, decision, notes, lesson }: { id: string; decision: Decision; notes?: string; lesson?: string }) =>
      client.decide(id, decision, notes, lesson),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["approvals", session.workspaceId] });
      qc.invalidateQueries({ queryKey: ["runs", session.workspaceId] });
    },
  });

  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [bulkNote, setBulkNote] = useState<string | null>(null);
  const canEdit = session.workspace.role !== "viewer";
  const selectable = (data ?? []).filter((i) => !i.compliance?.issues.some((x) => x.severity === "block"));
  const chosen = [...selected].filter((id) => data?.some((i) => i.id === id));
  const toggle = (id: string) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const bulk = useMutation({
    mutationFn: (decision: "approved" | "rejected") => client.decideMany(chosen, decision),
    onSuccess: (r, decision) => {
      setSelected(new Set());
      setBulkNote(`${r.done.length} ${decision === "approved" ? "approved and being scheduled" : "rejected"}` +
        (r.skipped.length ? `; ${r.skipped.length} skipped: ${r.skipped.map((x) => x.reason).join(" ")}` : "."));
      qc.invalidateQueries({ queryKey: ["approvals", session.workspaceId] });
      qc.invalidateQueries({ queryKey: ["runs", session.workspaceId] });
    },
  });

  if (isLoading) return <p className="p-6 text-sm text-neutral-500">Loading…</p>;

  return (
    <main className="page">
      <div>
        <h1 className="title">Approvals</h1>
        <p className="text-sm text-neutral-500">
          Posts wait here before the Publisher schedules them. Every post is checked against Facebook's monetization
          rules first; posts with problems can't be approved until they're fixed. Request changes to send a post back
          to the Creator with your notes.
        </p>
      </div>
      {decide.error && (
        <p className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" role="alert">
          {(decide.error as Error).message}
        </p>
      )}
      {canEdit && selectable.length > 1 && (
        <div className="card sticky top-2 z-10 flex flex-wrap items-center gap-3 px-4 py-2.5">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="h-4 w-4 accent-[#861424]"
              checked={chosen.length > 0 && chosen.length === selectable.length}
              onChange={(e) => setSelected(new Set(e.target.checked ? selectable.map((i) => i.id) : []))} />
            {chosen.length ? `${chosen.length} selected` : `Select all (${selectable.length})`}
          </label>
          <span className="text-xs text-neutral-500">Posts with rules problems can't be picked; fix them one by one.</span>
          <div className="ml-auto flex gap-2">
            <button type="button" disabled={!chosen.length || bulk.isPending} onClick={() => bulk.mutate("approved")}
              className="rounded-md bg-emerald-600 px-3 py-1.5 text-sm text-white disabled:opacity-40">
              Approve {chosen.length || ""}
            </button>
            <button type="button" disabled={!chosen.length || bulk.isPending}
              onClick={() => { if (window.confirm(`Reject ${chosen.length} posts?`)) bulk.mutate("rejected"); }}
              className="rounded-md px-3 py-1.5 text-sm text-red-600 disabled:opacity-40">Reject</button>
          </div>
        </div>
      )}
      {(bulkNote || bulk.error) && (
        <p role="status" className="rounded-md border border-gold-100 bg-gold-50 px-3 py-2 text-sm text-gold-700">
          {bulk.error ? (bulk.error as Error).message : bulkNote}
        </p>
      )}
      {!data?.length && (
        <p className="rounded-lg border border-dashed p-8 text-center text-sm text-neutral-500">
          Nothing waiting for review.
        </p>
      )}
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {data?.map((item) => (
          <ApprovalCard key={item.id} item={item} busy={decide.isPending || bulk.isPending} canEdit={canEdit}
            selected={selected.has(item.id)} onSelect={selectable.length > 1 && selectable.includes(item) ? () => toggle(item.id) : undefined}
            onDecide={(decision, notes, lesson) => decide.mutate({ id: item.id, decision, notes, lesson })} />
        ))}
      </div>
    </main>
  );
}

const PLATFORM_LABEL: Record<Platform, string> = { youtube: "YouTube", instagram: "Instagram", facebook: "Facebook" };

function ApprovalCard({ item, busy: pending, canEdit, selected, onSelect, onDecide }: {
  item: ApprovalItem; busy: boolean; canEdit: boolean; selected: boolean; onSelect?: () => void;
  onDecide: (d: Decision, notes?: string, lesson?: string) => void;
}) {
  const busy = pending || !canEdit;
  const [notes, setNotes] = useState("");
  const blocking = item.compliance?.issues.filter((i) => i.severity === "block") ?? [];
  // With blocking issues, "Request changes" can go without notes: the problems become the notes.
  const revisionNotes = notes.trim() || blocking.map((i) => i.message).join("\n");
  return (
    <article className={`flex flex-col gap-3 card p-4 ${selected ? "ring-2 ring-gold-400" : ""}`}>
      <Preview item={item} />
      <div className="flex items-center gap-2">
        {canEdit && onSelect && (
          <input type="checkbox" className="h-4 w-4 shrink-0 accent-[#861424]" checked={selected} onChange={onSelect}
            aria-label={`Select “${item.script?.title ?? item.idea.working_title}”`} />
        )}
        <span className="rounded border border-neutral-300 px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-neutral-600">
          {FORMAT_LABEL[item.format ?? "reel"]}
        </span>
        <h2 className="font-semibold">{item.script?.title ?? item.idea.working_title}</h2>
      </div>
      <p className="text-sm text-neutral-600">{item.idea.hook}</p>
      <p className="text-xs text-neutral-500">
        {item.idea.target_platforms.map((p) => PLATFORM_LABEL[p]).join(" · ")} · slot{" "}
        {new Date(item.idea.suggested_publish_at).toLocaleString(undefined, {
          weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
        })}
      </p>
      <RulesPanel report={item.compliance} />
      <ActivityToggle itemId={item.id} />
      <textarea value={notes} onChange={(e) => setNotes(e.target.value)}
        placeholder={blocking.length ? "Notes for the Creator (optional: the problems above are sent anyway)" : "Revision notes (optional)"}
        className="rounded-md border bg-white p-2 text-sm" rows={2} aria-label="Revision notes" />
      <div className="flex flex-wrap gap-2">
        <button disabled={busy || blocking.length > 0} onClick={() => onDecide("approved")}
          title={blocking.length ? "Fix the problems above first" : undefined}
          className="rounded-md bg-emerald-600 px-3 py-1.5 text-sm text-white disabled:cursor-not-allowed disabled:opacity-40">
          Approve & schedule
        </button>
        <button disabled={busy || !revisionNotes} onClick={() => onDecide("revise", revisionNotes, notes.trim())}
          className={`rounded-md border px-3 py-1.5 text-sm disabled:opacity-50 ${blocking.length ? "border-neutral-900 font-medium" : ""}`}>
          {blocking.length ? "Send back to fix" : "Request changes"}
        </button>
        <button disabled={busy} onClick={() => onDecide("rejected", notes.trim(), notes.trim())}
          className="ml-auto rounded-md px-3 py-1.5 text-sm text-red-600">Reject</button>
      </div>
    </article>
  );
}

/** Rules-check result: blocking problems (red), warnings (amber), or a pass. */
function RulesPanel({ report }: { report: RulesReport | null }) {
  if (!report) return null;
  const block = report.issues.filter((i) => i.severity === "block");
  const warn = report.issues.filter((i) => i.severity === "warn");
  if (!block.length && !warn.length)
    return <p className="text-xs font-medium text-emerald-800">✓ Rules check passed</p>;
  return (
    <div className="flex flex-col gap-2 text-sm">
      {block.length > 0 && (
        <div className="rounded-md border border-red-200 bg-red-50 p-2.5" role="alert">
          <p className="font-medium text-red-900">
            ✕ {block.length === 1 ? "1 problem" : `${block.length} problems`} to fix before approving
          </p>
          <ul className="mt-1 flex flex-col gap-1 text-red-900">
            {block.map((i) => (
              <li key={i.code}>
                {i.message}
                {i.excerpt && <span className="mt-0.5 block text-xs text-red-800">Found: “{i.excerpt}”</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {warn.length > 0 && (
        <div className="rounded-md border border-amber-200 bg-amber-50 p-2.5">
          <p className="font-medium text-amber-900">! {warn.length === 1 ? "1 warning" : `${warn.length} warnings`}</p>
          <ul className="mt-1 flex flex-col gap-1 text-amber-900">
            {warn.map((i) => (
              <li key={i.code}>
                {i.message}
                {i.excerpt && <span className="mt-0.5 block text-xs text-amber-800">Found: “{i.excerpt}”</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

const ASPECT: Record<string, string> = { reel: "aspect-[9/16]", story: "aspect-[9/16]", photo: "aspect-[4/5]", carousel: "aspect-[4/5]", video: "aspect-video" };

/** What the post will look like: the rendered video or image, or the text post itself. */
function Preview({ item }: { item: ApprovalItem }) {
  const aspect = ASPECT[item.format ?? "reel"] ?? "aspect-[9/16]";
  if (item.media_type === "none" || item.format === "text") {
    return (
      <div className="rounded-lg border bg-neutral-50 p-4 text-sm leading-relaxed whitespace-pre-line">
        {item.script?.caption ?? item.idea.hook}
      </div>
    );
  }
  if (item.format === "carousel") return <CarouselPreview item={item} />;
  if (item.preview_url && item.media_type === "video")
    return <video src={item.preview_url} controls playsInline className={`${aspect} w-full rounded-lg bg-black`} />;
  if (item.preview_url)
    return <img src={item.preview_url} alt={item.script?.overlay_text || item.idea.working_title}
      className={`${aspect} w-full rounded-lg bg-black object-cover`} />;
  // Demo mode has no rendered file; show the hook the way it would be drawn on the media.
  return (
    <div className={`flex ${aspect} w-full items-center justify-center rounded-lg bg-gradient-to-b from-indigo-950 via-slate-900 to-black p-6`}>
      <p className="text-center text-2xl font-extrabold uppercase leading-tight text-white [text-shadow:0_2px_6px_#000]">
        {item.script?.overlay_text || item.idea.hook}
      </p>
    </div>
  );
}

/** Swipeable slides (rendered images, or the slide text in demo mode). */
function CarouselPreview({ item }: { item: ApprovalItem }) {
  const urls = item.preview_urls ?? [];
  const slides = item.script?.slides ?? [];
  const count = Math.max(urls.length, slides.length);
  return (
    <div>
      <div className="flex snap-x snap-mandatory gap-2 overflow-x-auto pb-1" aria-label={`Carousel, ${count} slides`}>
        {Array.from({ length: count }, (_, i) => (
          <div key={i} className="relative aspect-[4/5] w-[85%] shrink-0 snap-center overflow-hidden rounded-lg bg-ink">
            {urls[i] ? <img src={urls[i]} alt={slides[i]?.headline ?? `Slide ${i + 1}`} className="h-full w-full object-cover" /> : (
              <div className="flex h-full flex-col justify-center gap-2 p-5 text-white">
                <p className="text-lg font-bold leading-tight">{slides[i]?.headline}</p>
                <p className="text-sm text-white/80">{slides[i]?.body}</p>
              </div>
            )}
            {!urls[i] && <span className="absolute bottom-2 right-2 rounded bg-black/50 px-1.5 text-xs text-white">{i + 1}/{count}</span>}
          </div>
        ))}
      </div>
      <p className="mt-1 text-xs text-neutral-500">Swipe to see all {count} slides</p>
    </div>
  );
}

