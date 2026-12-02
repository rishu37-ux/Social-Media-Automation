// Typed fetch wrapper. Run `npm run gen:api` to regenerate types from FastAPI's OpenAPI schema.
const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Platform = "youtube" | "instagram" | "facebook";
export type Decision = "approved" | "rejected" | "revise";

export interface ApprovalItem {
  id: string;
  idea: { working_title: string; hook: string; target_platforms: Platform[]; suggested_publish_at: string };
  script: { title: string; description: string; hashtags: string[]; scenes: { voiceover: string }[] } | null;
  preview_url: string;
}

async function request<T>(path: string, init: RequestInit & { token: string; workspaceId: string }): Promise<T> {
  const { token, workspaceId, ...rest } = init;
  const res = await fetch(`${BASE}${path}`, {
    ...rest,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Workspace-Id": workspaceId,
      ...rest.headers,
    },
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = (token: string, workspaceId: string) => ({
  approvals: () => request<ApprovalItem[]>("/api/approvals", { token, workspaceId }),
  decide: (id: string, decision: Decision, notes = "") =>
    request(`/api/items/${id}/decision`, { method: "POST", body: JSON.stringify({ decision, notes }), token, workspaceId }),
  startRun: (briefId: string) =>
    request<{ run_id: string }>(`/api/briefs/${briefId}/runs`, { method: "POST", token, workspaceId }),
  connectUrl: (provider: "meta" | "youtube") =>
    request<{ url: string }>(`/api/accounts/${provider}/connect`, { token, workspaceId }),
  dailyViews: (days = 30) =>
    request<{ day: string; platform: Platform; views: number }[]>(`/api/analytics/daily?days=${days}`, { token, workspaceId }),
});
