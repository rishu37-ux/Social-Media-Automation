"use client";

import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Platform } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

const COLORS: Record<Platform, string> = { youtube: "#2a6fdb", instagram: "#d1495b", facebook: "#3a9d5d" };
const LABEL: Record<Platform, string> = { youtube: "YouTube", instagram: "Instagram", facebook: "Facebook" };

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

  return (
    <main className="p-4 sm:p-6">
      <h1 className="mb-4 text-xl font-semibold">Total views per day (last 30 days)</h1>
      <div className="h-80 rounded-xl border bg-white p-4">
        <ResponsiveContainer>
          <LineChart data={rows}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="day" />
            <YAxis />
            <Tooltip />
            <Legend />
            {(Object.keys(COLORS) as Platform[]).map((p) => (
              <Line key={p} name={LABEL[p]} type="monotone" dataKey={p} stroke={COLORS[p]} dot={false} strokeWidth={2} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </main>
  );
}
