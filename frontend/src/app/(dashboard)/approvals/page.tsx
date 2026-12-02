"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApprovalItem, type Decision } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { useStudioSession } from "@/lib/session";

export default function ApprovalsPage() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["approvals", session.workspaceId], queryFn: client.approvals, refetchInterval: DEMO ? 2_000 : 15_000 });
  const decide = useMutation({
    mutationFn: ({ id, decision, notes }: { id: string; decision: Decision; notes?: string }) =>
      client.decide(id, decision, notes),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["approvals", session.workspaceId] });
      qc.invalidateQueries({ queryKey: ["runs", session.workspaceId] });
    },
  });

  if (isLoading) return <p className="p-6 text-sm text-neutral-500">Loading…</p>;

  return (
    <main className="flex flex-col gap-4 p-4 sm:p-6">
      <div>
        <h1 className="text-xl font-semibold">Approvals</h1>
        <p className="text-sm text-neutral-500">
          Rendered videos wait here before the Publisher schedules them. Request changes to send a video back to the
          Creator with your notes.
        </p>
      </div>
      {!data?.length && (
        <p className="rounded-lg border border-dashed p-8 text-center text-sm text-neutral-500">
          Nothing waiting for review.
        </p>
      )}
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {data?.map((item) => (
          <ApprovalCard key={item.id} item={item} busy={decide.isPending} canEdit={session.workspace.role !== "viewer"}
            onDecide={(decision, notes) => decide.mutate({ id: item.id, decision, notes })} />
        ))}
      </div>
    </main>
  );
}

function ApprovalCard({ item, busy: pending, canEdit, onDecide }: {
  item: ApprovalItem; busy: boolean; canEdit: boolean; onDecide: (d: Decision, notes?: string) => void;
}) {
  const busy = pending || !canEdit;
  const [notes, setNotes] = useState("");
  return (
    <article className="flex flex-col gap-3 rounded-xl border bg-white p-4">
      {item.preview_url ? (
        <video src={item.preview_url} controls playsInline className="aspect-[9/16] w-full rounded-lg bg-black" />
      ) : (
        // Demo mode has no rendered file; show the hook the way the captions would.
        <div className="flex aspect-[9/16] w-full items-center justify-center rounded-lg bg-gradient-to-b from-indigo-950 via-slate-900 to-black p-6">
          <p className="text-center text-2xl font-extrabold uppercase leading-tight text-white [text-shadow:0_2px_6px_#000]">
            {item.idea.hook}
          </p>
        </div>
      )}
      <h2 className="font-semibold">{item.script?.title ?? item.idea.working_title}</h2>
      <p className="text-sm text-neutral-600">{item.idea.hook}</p>
      <p className="text-xs text-neutral-500">
        {item.idea.target_platforms.join(" · ")} — {new Date(item.idea.suggested_publish_at).toLocaleString()}
      </p>
      <textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Revision notes (optional)"
        className="rounded-md border bg-white p-2 text-sm" rows={2} />
      <div className="flex gap-2">
        <button disabled={busy} onClick={() => onDecide("approved")}
          className="rounded-md bg-emerald-600 px-3 py-1.5 text-sm text-white">Approve & schedule</button>
        <button disabled={busy || !notes} onClick={() => onDecide("revise", notes)}
          className="rounded-md border px-3 py-1.5 text-sm">Request changes</button>
        <button disabled={busy} onClick={() => onDecide("rejected")}
          className="ml-auto rounded-md px-3 py-1.5 text-sm text-red-600">Reject</button>
      </div>
    </article>
  );
}
