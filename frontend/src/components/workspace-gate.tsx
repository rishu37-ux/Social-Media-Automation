"use client";

import { useAuth } from "@clerk/nextjs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { DEMO_WORKSPACE } from "@/lib/demo";
import { WorkspaceContext, readStoredWorkspace, storeWorkspace, useClerkToken } from "@/lib/session";

/** Resolves which workspace the dashboard acts in, then renders children inside it. */
export function WorkspaceGate({ children }: { children: React.ReactNode }) {
  // Same expression as lib/demo-flag.ts, inlined so production builds drop @/lib/demo.
  if (process.env.NEXT_PUBLIC_DEMO_MODE === "1" && process.env.NODE_ENV !== "production")
    return <WorkspaceContext.Provider value={{ workspace: DEMO_WORKSPACE }}>{children}</WorkspaceContext.Provider>;
  return <ClerkWorkspaceGate>{children}</ClerkWorkspaceGate>;
}

function ClerkWorkspaceGate({ children }: { children: React.ReactNode }) {
  const { isLoaded, userId } = useAuth();
  const getToken = useClerkToken();
  const client = useMemo(() => api({ getToken }), [getToken]);
  const qc = useQueryClient();

  const { data: workspaces, error, isLoading } = useQuery({
    queryKey: ["me", "workspaces", userId],
    queryFn: client.myWorkspaces,
    enabled: isLoaded && !!userId,
  });

  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    if (userId) setSelected(readStoredWorkspace(userId));
  }, [userId]);

  const create = useMutation({
    mutationFn: client.createWorkspace,
    onSuccess: (ws) => {
      if (userId) storeWorkspace(userId, ws.id);
      setSelected(ws.id);
      qc.invalidateQueries({ queryKey: ["me", "workspaces"] });
    },
  });

  if (!isLoaded || isLoading) return <p className="p-6 text-sm text-neutral-500">Loading…</p>;
  if (error) return <p className="p-6 text-sm text-red-600">Could not load workspaces: {String(error)}</p>;
  if (!workspaces?.length) return <CreateWorkspace busy={create.isPending} onCreate={(n) => create.mutate(n)} />;

  const workspace = workspaces.find((w) => w.id === selected) ?? workspaces[0];
  const choose = (id: string) => {
    if (userId) storeWorkspace(userId, id);
    setSelected(id);
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" }); // drop other workspace's data
  };

  return (
    <WorkspaceContext.Provider value={{ workspace }}>
      {workspaces.length > 1 && (
        <div className="border-b px-6 py-2 text-sm">
          <label>
            Workspace{" "}
            <select value={workspace.id} onChange={(e) => choose(e.target.value)} className="rounded border px-2 py-1">
              {workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} ({w.role})
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {children}
    </WorkspaceContext.Provider>
  );
}

function CreateWorkspace({ busy, onCreate }: { busy: boolean; onCreate: (name: string) => void }) {
  const [name, setName] = useState("");
  return (
    <form
      className="mx-auto mt-24 flex max-w-sm flex-col gap-3 p-6"
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim()) onCreate(name.trim());
      }}
    >
      <h1 className="text-lg font-semibold">Create your first workspace</h1>
      <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Space Facts Channel"
        className="rounded-md border p-2" />
      <button disabled={busy || !name.trim()} className="rounded-md bg-black px-3 py-2 text-white disabled:opacity-50">
        Create
      </button>
    </form>
  );
}
