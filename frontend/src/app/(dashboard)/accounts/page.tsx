"use client";

import { api } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

export default function AccountsPage() {
  const { token, workspaceId } = useStudioSession();
  const connect = async (provider: "meta" | "youtube") => {
    const { url } = await api(token, workspaceId).connectUrl(provider);
    window.location.href = url; // OAuth consent; backend callback redirects back here
  };
  return (
    <main className="flex flex-col gap-4 p-6">
      <h1 className="text-xl font-semibold">Connected accounts</h1>
      <div className="flex flex-wrap gap-3">
        <button onClick={() => connect("meta")} className="rounded-md border px-4 py-2">
          Connect Facebook Pages + Instagram
        </button>
        <button onClick={() => connect("youtube")} className="rounded-md border px-4 py-2">
          Connect YouTube channel
        </button>
      </div>
    </main>
  );
}
