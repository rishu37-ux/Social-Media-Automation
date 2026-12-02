"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApprovalItem, type Decision } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

export default function ApprovalsPage() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["approvals", session.workspaceId], queryFn: client.approvals, refetchInterval: 15_000 });
  const decide = useMutation({
    mutationFn: ({ id, decision, notes }: { id: string; decision: Decision; notes?: string }) =>
      client.decide(id, decision, notes),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["approvals", session.workspaceId] }),
  });

  if (isLoading) return <p className="p-6 text-sm text-neutral-500">Loading…</p>;
  if (!data?.length) return <p className="p-6 text-sm text-neutral-500">Nothing waiting for review.</p>;

  return (
    <main className="grid gap-6 p-6 md:grid-cols-2 xl:grid-cols-3">
      {data.map((item) => (
        <ApprovalCard key={item.id} item={item} busy={decide.isPending} canEdit={session.workspace.role !== "viewer"}
          onDecide={(decision, notes) => decide.mutate({ id: item.id, decision, notes })} />
      ))}
    </main>
  );
}

function ApprovalCard({ item, busy: pending, canEdit, onDecide }: {
  item: ApprovalItem; busy: boolean; canEdit: boolean; onDecide: (d: Decision, notes?: string) => void;
}) {
  const busy = pending || !canEdit;
  const [notes, setNotes] = useState("");
  return (
    <article className="flex flex-col gap-3 rounded-xl border p-4">
      <video src={item.preview_url} controls playsInline className="aspect-[9/16] w-full rounded-lg bg-black" />
      <h2 className="font-semibold">{item.script?.title ?? item.idea.working_title}</h2>
      <p className="text-sm text-neutral-600">{item.idea.hook}</p>
      <p className="text-xs text-neutral-500">
        {item.idea.target_platforms.join(" · ")} — {new Date(item.idea.suggested_publish_at).toLocaleString()}
      </p>
      <textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Revision notes (optional)"
        className="rounded-md border p-2 text-sm" rows={2} />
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
