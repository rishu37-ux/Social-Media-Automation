"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Platform } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

const LABEL: Record<Platform, string> = { youtube: "YouTube", instagram: "Instagram", facebook: "Facebook Page" };

export default function AccountsPage() {
  const session = useStudioSession();
  const client = api(session);
  const accounts = useQuery({ queryKey: ["accounts", session.workspaceId], queryFn: client.accounts });
  const [error, setError] = useState<string | null>(null);
  const canEdit = session.workspace.role !== "viewer";

  const connect = async (provider: "meta" | "youtube") => {
    setError(null);
    try {
      const { url } = await client.connectUrl(provider);
      window.location.href = url; // OAuth consent; the backend callback redirects back here
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <main className="flex flex-col gap-4 p-4 sm:p-6">
      <h1 className="text-xl font-semibold">Connected accounts</h1>
      <ul className="divide-y rounded-xl border bg-white">
        {accounts.data?.map((a) => (
          <li key={a.id} className="flex items-center justify-between px-4 py-3 text-sm">
            <span>
              <span className="font-medium">{a.display_name}</span>
              <span className="ml-2 text-neutral-500">{LABEL[a.platform]}</span>
            </span>
            <span className={`rounded-full px-2 py-0.5 text-xs ${a.status === "active" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-900"}`}>
              {a.status === "active" ? "Connected" : "Reconnect needed"}
            </span>
          </li>
        ))}
        {accounts.data?.length === 0 && <li className="px-4 py-6 text-sm text-neutral-500">No accounts connected yet.</li>}
      </ul>
      {canEdit && (
        <div className="flex flex-wrap gap-3">
          <button onClick={() => connect("meta")} className="rounded-md border bg-white px-4 py-2 text-sm">
            Connect Facebook Pages + Instagram
          </button>
          <button onClick={() => connect("youtube")} className="rounded-md border bg-white px-4 py-2 text-sm">
            Connect YouTube channel
          </button>
        </div>
      )}
      {error && <p className="text-sm text-red-600">{error}</p>}
    </main>
  );
}
