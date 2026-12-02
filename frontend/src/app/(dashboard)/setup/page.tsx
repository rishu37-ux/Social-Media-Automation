"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, type SettingsGroup } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

/** Short how-to shown under each service: where to get the key. */
const HELP: Record<string, React.ReactNode> = {
  ai: (
    <>
      The AI behind the agents. Choose the provider and paste its key; the easiest place is{" "}
      <Link href="/ai" className="text-blue-700 underline">AI, voice &amp; video</Link>, which also lists models.
    </>
  ),
  voice: <>Voice for videos. &quot;auto&quot; uses ElevenLabs when its key is saved, else free Edge voices.</>,
  pixabay: <>Free key from pixabay.com/api/docs. A second source of free stock photos and video.</>,
  storage: (
    <>
      Rendered videos and images are stored here; Facebook downloads them from it. Create a private bucket and an
      access key that can read and write it (AWS S3, or Cloudflare R2 with its endpoint URL).
    </>
  ),
  pexels: <>Free key from pexels.com/api. Used for stock photos and b-roll.</>,
  meta: null, // has its own step list below
  google: <>Only needed for YouTube. Google Cloud console → OAuth client (Web application).</>,
};

export default function SetupPage() {
  const session = useStudioSession();
  const client = api(session);
  const setup = useQuery({ queryKey: ["setup", session.workspaceId], queryFn: client.setup });
  const isAdmin = setup.data?.is_admin ?? false;
  const settings = useQuery({ queryKey: ["settings"], queryFn: client.settings, enabled: isAdmin });

  const required = setup.data?.steps.filter((s) => !s.optional) ?? [];
  const doneCount = required.filter((s) => s.done).length;

  return (
    <main className="page">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-ink">Setup</h1>
        <p className="text-sm text-neutral-500">
          Everything Social Studio needs, in one place. Keys you save here are encrypted and never shown again in
          full.
        </p>
      </div>

      <section className="card p-4" aria-label="Checklist">
        {setup.isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
        {setup.data && (
          <>
            <div className="mb-3 flex flex-wrap items-center gap-3">
              <h2 className="font-medium">
                {doneCount === required.length ? "Ready to publish" : `${doneCount} of ${required.length} steps done`}
              </h2>
              <div className="h-2 min-w-32 flex-1 rounded-full bg-neutral-100">
                <div className="h-2 rounded-full bg-emerald-500" style={{ width: `${(doneCount / Math.max(required.length, 1)) * 100}%` }} />
              </div>
            </div>
            <ol className="flex flex-col gap-1.5 text-sm">
              {setup.data.steps.map((s) => (
                <li key={s.id} className="flex items-center gap-2">
                  <span aria-hidden className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-bold ${s.done ? "bg-emerald-500 text-white" : "border border-neutral-300 text-transparent"}`}>✓</span>
                  <span className={s.done ? "text-neutral-500" : ""}>{s.title}</span>
                  {s.optional && <span className="text-xs text-neutral-400">optional</span>}
                  {!s.done && (
                    <Link href={s.href} className="ml-auto text-xs font-medium text-blue-700 underline">
                      Open →
                    </Link>
                  )}
                </li>
              ))}
            </ol>
          </>
        )}
      </section>

      {setup.data && !isAdmin && (
        <p className="rounded-md border bg-neutral-50 px-3 py-2 text-sm text-neutral-700">
          Keys are managed by this installation&apos;s admin (the first person who signed in).
        </p>
      )}
      {isAdmin && settings.data?.map((g) => (
        <ServiceCard key={g.group} group={g} redirect={g.group === "meta" ? setup.data?.redirect_urls.meta
          : g.group === "google" ? setup.data?.redirect_urls.google : undefined} />
      ))}
    </main>
  );
}

function ServiceCard({ group, redirect }: { group: SettingsGroup; redirect?: string }) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [test, setTest] = useState<{ ok: boolean; message: string } | null>(null);
  const changed = Object.fromEntries(Object.entries(draft).filter(([, v]) => v.trim() !== ""));
  const configured = group.fields.some((f) => f.source !== "none");

  const save = useMutation({
    mutationFn: (values: Record<string, string | null>) => client.saveSettings(values),
    onSuccess: (data) => {
      qc.setQueryData(["settings"], data);
      qc.invalidateQueries({ queryKey: ["setup"] });
      setDraft({});
      setTest(null);
    },
  });
  const runTest = useMutation({ mutationFn: () => client.testSettings(group.group), onSuccess: setTest });

  return (
    <section id={group.group} className="scroll-mt-24 card p-4" aria-labelledby={`h-${group.group}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 id={`h-${group.group}`} className="font-medium">{group.title}</h2>
        <span className={`rounded-full px-2 py-0.5 text-xs ${configured ? "bg-emerald-100 text-emerald-900" : "bg-neutral-100 text-neutral-600"}`}>
          {configured ? "Configured" : "Not set"}
        </span>
      </div>
      {HELP[group.group] && <p className="mt-1 text-sm text-neutral-500">{HELP[group.group]}</p>}

      {group.group === "meta" && <MetaSteps redirect={redirect} />}
      {group.group === "google" && redirect && <CopyLine label="Authorized redirect URI" value={redirect} />}

      <form className="mt-3 grid gap-3 sm:grid-cols-2"
        onSubmit={(e) => { e.preventDefault(); if (Object.keys(changed).length) save.mutate(changed); }}>
        {group.fields.map((f) => (
          <div key={f.key} className="flex min-w-0 flex-col gap-1">
            <label htmlFor={`set-${f.key}`} className="text-sm font-medium">{f.label}</label>
            {f.options?.length ? (
              <select id={`set-${f.key}`} className="input" value={draft[f.key] ?? f.preview ?? ""}
                onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}>
                {!f.preview && <option value="">{`Default (${f.placeholder})`}</option>}
                {f.options.map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : (
              <input id={`set-${f.key}`} className="input" type={f.secret ? "password" : "text"} autoComplete="off"
                spellCheck={false} value={draft[f.key] ?? ""}
                placeholder={f.preview ? (f.secret ? `Saved: ${f.preview}` : f.preview) : f.placeholder}
                onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))} />
            )}
            <span className="flex items-center gap-2 text-xs text-neutral-500">
              {f.source === "portal" && <>Saved here</>}
              {f.source === "server" && <>From the server&apos;s .env</>}
              {f.source === "none" && <>Not set</>}
              {f.source === "portal" && (
                <button type="button" className="text-red-700 underline" onClick={() => save.mutate({ [f.key]: null })}>
                  Clear
                </button>
              )}
            </span>
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
          <button type="submit" disabled={!Object.keys(changed).length || save.isPending}
            className="rounded-md bg-neutral-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40">
            {save.isPending ? "Saving…" : "Save"}
          </button>
          <button type="button" onClick={() => runTest.mutate()} disabled={runTest.isPending}
            className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-50">
            {runTest.isPending ? "Testing…" : "Test connection"}
          </button>
          {test && (
            <span role="status" className={`text-sm ${test.ok ? "text-emerald-800" : "text-red-700"}`}>
              {test.ok ? "✓ " : "✕ "}{test.message}
            </span>
          )}
          {save.error && <span className="text-sm text-red-700">{(save.error as Error).message}</span>}
        </div>
      </form>
    </section>
  );
}

function MetaSteps({ redirect }: { redirect?: string }) {
  return (
    <div className="mt-2 flex flex-col gap-2 text-sm text-neutral-700">
      <ol className="list-decimal space-y-1 pl-5">
        <li>Go to developers.facebook.com → <b>My Apps</b> → <b>Create App</b>, type <b>Business</b>.</li>
        <li>Add the product <b>Facebook Login for Business</b>.</li>
        <li>In its settings, add the redirect URL below under <b>Valid OAuth Redirect URIs</b>.</li>
        <li>Copy the <b>App ID</b> and <b>App secret</b> (App settings → Basic) into the fields below, then Save and Test.</li>
        <li>Open <Link href="/accounts" className="text-blue-700 underline">Accounts</Link> and connect your Facebook Page.</li>
      </ol>
      <p className="text-xs text-neutral-500">
        For your own Page you can keep the app in Development mode: you&apos;re its admin, so no App Review is
        needed. Review is only needed to connect other people&apos;s Pages.
      </p>
      {redirect && <CopyLine label="Redirect URL" value={redirect} />}
    </div>
  );
}

function CopyLine({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="mt-2 flex min-w-0 flex-wrap items-center gap-2 text-sm">
      <span className="text-neutral-500">{label}:</span>
      <code className="min-w-0 break-all rounded bg-neutral-100 px-1.5 py-0.5 text-xs">{value}</code>
      <button type="button" className="rounded border px-2 py-0.5 text-xs" onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch {
          /* clipboard refused: the value is selectable text */
        }
      }}>
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}
