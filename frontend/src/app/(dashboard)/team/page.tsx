"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { AUTH_MODE } from "@/lib/auth";
import { useStudioSession } from "@/lib/session";

export default function TeamPage() {
  const session = useStudioSession();
  const client = api(session);
  const setup = useQuery({ queryKey: ["setup", session.workspaceId], queryFn: client.setup });
  const isAdmin = setup.data?.is_admin ?? false;

  if (AUTH_MODE === "clerk")
    return (
      <main className="page">
        <h1 className="title">Team &amp; account</h1>
        <p className="card p-5 text-sm text-neutral-700">This portal signs in with Clerk. Manage people and passwords in your Clerk dashboard.</p>
      </main>
    );
  return (
    <main className="page">
      <div>
        <p className="eyebrow">Setup</p>
        <h1 className="title mt-1">Team &amp; account</h1>
        <p className="mt-1 text-sm text-neutral-600">Add the people who work in this studio, and change your password.</p>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        {isAdmin ? <Members /> : (
          <p className="card p-5 text-sm text-neutral-700">The portal admin adds team members. Ask them if someone needs access.</p>
        )}
        <PasswordCard />
      </div>
    </main>
  );
}

function Members() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const members = useQuery({ queryKey: ["team"], queryFn: client.teamMembers });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("editor");
  const add = useMutation({
    mutationFn: () => client.addTeamMember({ email, password, role, workspace_id: session.workspaceId }),
    onSuccess: () => {
      setEmail("");
      setPassword("");
      qc.invalidateQueries({ queryKey: ["team"] });
    },
  });
  const canInvite = session.workspace.role === "owner";
  return (
    <section className="card p-5" aria-labelledby="members">
      <h2 id="members" className="font-semibold text-ink">People</h2>
      <ul className="mt-3 divide-y divide-[#efe7dc]">
        {members.data?.map((m) => (
          <li key={m.id} className="flex items-center gap-3 py-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-ink font-display text-sm font-semibold uppercase text-gold-400">{m.email[0]}</span>
            <span className="min-w-0 flex-1 truncate text-sm text-ink">{m.email}</span>
            <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${m.is_admin ? "bg-gold-100 text-gold-700" : "bg-neutral-100 text-neutral-600"}`}>
              {m.is_admin ? "Admin" : "Member"}
            </span>
          </li>
        ))}
      </ul>
      {canInvite && (
        <form className="mt-5 grid gap-3 border-t border-[#efe7dc] pt-5 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <h3 className="text-sm font-semibold text-ink sm:col-span-2">Add a person to “{session.workspace.name}”</h3>
          <label className="flex flex-col gap-1.5 text-sm font-medium">Email
            <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium">Temporary password
            <input className="input" type="text" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 8 characters" autoComplete="off" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium">Role
            <select className="input" value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="editor">Editor: creates and approves posts</option>
              <option value="viewer">Viewer: can only look</option>
              <option value="owner">Owner: full control of this workspace</option>
            </select>
          </label>
          <div className="flex items-end">
            <button type="submit" disabled={add.isPending} className="btn-primary w-full">{add.isPending ? "Adding…" : "Add person"}</button>
          </div>
          {add.error && <p className="text-sm text-red-700 sm:col-span-2">{(add.error as Error).message}</p>}
          {add.isSuccess && <p className="text-sm text-emerald-700 sm:col-span-2">Added. Share the email and temporary password with them; they can change it here after signing in.</p>}
        </form>
      )}
    </section>
  );
}

function PasswordCard() {
  const session = useStudioSession();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const change = useMutation({
    mutationFn: () => api(session).changePassword(current, next),
    onSuccess: () => { setCurrent(""); setNext(""); },
  });
  return (
    <form className="card flex flex-col gap-3 p-5" onSubmit={(e) => { e.preventDefault(); change.mutate(); }}>
      <h2 className="font-semibold text-ink">Change your password</h2>
      <label className="flex flex-col gap-1.5 text-sm font-medium">Current password
        <input className="input" type="password" required autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1.5 text-sm font-medium">New password
        <input className="input" type="password" required minLength={8} autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
      </label>
      <button type="submit" disabled={change.isPending} className="btn-primary self-start">{change.isPending ? "Saving…" : "Change password"}</button>
      {change.error && <p className="text-sm text-red-700">{(change.error as Error).message}</p>}
      {change.isSuccess && <p className="text-sm text-emerald-700">Password changed.</p>}
    </form>
  );
}
