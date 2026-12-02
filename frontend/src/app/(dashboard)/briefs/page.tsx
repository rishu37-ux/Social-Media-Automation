"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, type Brief, type BriefInput, type Platform, type SocialAccount } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

const PLATFORM_LABEL: Record<Platform, string> = { youtube: "YouTube", instagram: "Instagram", facebook: "Facebook" };
const LANGUAGES = [
  ["en", "English"], ["es", "Spanish"], ["pt-BR", "Portuguese (Brazil)"], ["fr", "French"], ["de", "German"],
  ["hi", "Hindi"],
] as const;

const EMPTY: BriefInput = {
  niche: "", audience: "", tone: "", language: "en", videos_per_run: 5, style_guide: "",
  banned_topics: [], account_ids: [], auto_publish: false,
};

export default function BriefsPage() {
  const session = useStudioSession();
  const client = api(session);
  const canEdit = session.workspace.role !== "viewer";
  const briefs = useQuery({ queryKey: ["briefs", session.workspaceId], queryFn: client.briefs });
  const accounts = useQuery({ queryKey: ["accounts", session.workspaceId], queryFn: client.accounts });
  const accountName = (id: string) => accounts.data?.find((a) => a.id === id)?.display_name ?? "Removed account";

  return (
    <main className="flex flex-col gap-4 p-4 sm:p-6">
      <div>
        <h1 className="text-xl font-semibold">Channel briefs</h1>
        <p className="text-sm text-neutral-500">
          A brief tells the agents what a channel is about. The Strategist plans from it, the Creator writes in its
          tone, and the Publisher posts to its accounts.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_26rem] lg:items-start">
        <section className="flex min-w-0 flex-col gap-3" aria-label="Existing briefs">
          {briefs.isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
          {briefs.data?.length === 0 && (
            <p className="rounded-lg border border-dashed p-8 text-center text-sm text-neutral-500">
              No briefs yet. {canEdit ? "Create the first one with the form." : "An editor can create one."}
            </p>
          )}
          {briefs.data?.map((b) => <BriefCard key={b.id} brief={b} accountName={accountName} />)}
        </section>

        {canEdit && <NewBriefForm accounts={accounts.data} accountsLoading={accounts.isLoading} />}
      </div>
    </main>
  );
}

function BriefCard({ brief, accountName }: { brief: Brief; accountName: (id: string) => string }) {
  return (
    <article className="rounded-xl border bg-white p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-medium">{brief.niche}</h2>
        {brief.auto_publish ? (
          <span className="rounded-full bg-blue-100 px-2 py-0.5 text-xs text-blue-800">Auto-publish</span>
        ) : (
          <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-xs text-neutral-700">Review before publishing</span>
        )}
      </div>
      <dl className="mt-3 grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[8rem_minmax(0,1fr)]">
        {brief.audience && (<><dt className="text-neutral-500">Audience</dt><dd>{brief.audience}</dd></>)}
        {brief.tone && (<><dt className="text-neutral-500">Tone</dt><dd>{brief.tone}</dd></>)}
        <dt className="text-neutral-500">Videos per run</dt>
        <dd>{brief.videos_per_run} · {LANGUAGES.find(([c]) => c === brief.language)?.[1] ?? brief.language}</dd>
        <dt className="text-neutral-500">Publishes to</dt>
        <dd>{brief.account_ids.map(accountName).join(", ") || "–"}</dd>
        {brief.banned_topics.length > 0 && (
          <>
            <dt className="text-neutral-500">Never cover</dt>
            <dd className="flex flex-wrap gap-1">
              {brief.banned_topics.map((t) => (
                <span key={t} className="rounded border bg-neutral-50 px-1.5 py-0.5 text-xs">{t}</span>
              ))}
            </dd>
          </>
        )}
      </dl>
    </article>
  );
}

function NewBriefForm({ accounts, accountsLoading }: { accounts?: SocialAccount[]; accountsLoading: boolean }) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [form, setForm] = useState<BriefInput>(EMPTY);
  const [topics, setTopics] = useState("");
  const [created, setCreated] = useState<string | null>(null);
  const set = <K extends keyof BriefInput>(k: K, v: BriefInput[K]) => setForm((f) => ({ ...f, [k]: v }));

  const usable = accounts?.filter((a) => a.status === "active") ?? [];
  const chosen = usable.filter((a) => form.account_ids.includes(a.id));
  const duplicatePlatform = chosen.find((a, i) => chosen.findIndex((b) => b.platform === a.platform) !== i);
  const parsedTopics = topics.split(",").map((t) => t.trim()).filter(Boolean);
  const ready =
    form.niche.trim().length >= 3 && form.audience.trim().length >= 3 && form.tone.trim().length >= 2 &&
    chosen.length > 0 && !duplicatePlatform;

  const create = useMutation({
    mutationFn: () => client.createBrief({ ...form, banned_topics: parsedTopics }),
    onSuccess: (brief) => {
      qc.invalidateQueries({ queryKey: ["briefs", session.workspaceId] });
      setCreated(brief.niche);
      setForm(EMPTY);
      setTopics("");
    },
  });

  const toggleAccount = (id: string) =>
    set("account_ids", form.account_ids.includes(id) ? form.account_ids.filter((x) => x !== id) : [...form.account_ids, id]);

  return (
    <form
      className="flex flex-col gap-4 rounded-xl border bg-white p-4"
      onSubmit={(e) => {
        e.preventDefault();
        setCreated(null);
        if (ready) create.mutate();
      }}
    >
      <h2 className="font-medium">New brief</h2>

      <Field id="brief-niche" label="Niche" hint="What the channel covers, in a few words.">
        <input id="brief-niche" value={form.niche} onChange={(e) => set("niche", e.target.value)} maxLength={200}
          placeholder="Deep-sea creatures" className="input" required />
      </Field>
      <Field id="brief-audience" label="Audience" hint="Who watches and what they want from it.">
        <input id="brief-audience" value={form.audience} onChange={(e) => set("audience", e.target.value)}
          maxLength={500} placeholder="Curious adults 18-34 who like strange nature facts" className="input" required />
      </Field>
      <Field id="brief-tone" label="Tone">
        <input id="brief-tone" value={form.tone} onChange={(e) => set("tone", e.target.value)} maxLength={200}
          placeholder="Calm and awed, no clickbait" className="input" required />
      </Field>

      <div className="grid grid-cols-2 gap-3">
        <Field id="brief-language" label="Language">
          <select id="brief-language" value={form.language} onChange={(e) => set("language", e.target.value)} className="input">
            {LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>
        </Field>
        <Field id="brief-count" label="Videos per run">
          <input id="brief-count" type="number" min={1} max={10} value={form.videos_per_run}
            onChange={(e) => set("videos_per_run", Math.min(10, Math.max(1, Number(e.target.value) || 1)))} className="input" />
        </Field>
      </div>

      <fieldset className="flex flex-col gap-1.5">
        <legend className="mb-1 text-sm font-medium">Publish to</legend>
        {accountsLoading && <p className="text-sm text-neutral-500">Loading accounts…</p>}
        {!accountsLoading && usable.length === 0 && (
          <p className="text-sm text-neutral-600">
            No connected accounts. <Link href="/accounts" className="text-blue-700 underline">Connect one</Link> first.
          </p>
        )}
        {usable.map((a) => (
          <label key={a.id} className="flex items-center gap-2 text-sm">
            <input id={`brief-account-${a.id}`} type="checkbox" checked={form.account_ids.includes(a.id)}
              onChange={() => toggleAccount(a.id)} />
            <span>{a.display_name}</span>
            <span className="text-neutral-500">{PLATFORM_LABEL[a.platform]}</span>
          </label>
        ))}
        {duplicatePlatform && (
          <p className="text-sm text-red-700">
            Pick one {PLATFORM_LABEL[duplicatePlatform.platform]} account: the Publisher posts to one account per platform.
          </p>
        )}
      </fieldset>

      <Field id="brief-banned" label="Never cover" hint="Comma-separated topics the agents must avoid.">
        <input id="brief-banned" value={topics} onChange={(e) => setTopics(e.target.value)}
          placeholder="gore, conspiracy theories" className="input" />
      </Field>
      <Field id="brief-style" label="Style guide" hint="Optional. House rules for scripts: phrases to use or avoid, sign-off, pacing.">
        <textarea id="brief-style" value={form.style_guide} onChange={(e) => set("style_guide", e.target.value)}
          rows={3} maxLength={4000} className="input" />
      </Field>

      <label className="flex items-start gap-2 text-sm">
        <input id="brief-auto" type="checkbox" className="mt-0.5" checked={form.auto_publish}
          onChange={(e) => set("auto_publish", e.target.checked)} />
        <span>
          <span className="font-medium">Publish without review</span>
          <span className="block text-neutral-500">
            Videos are scheduled as soon as they render, without waiting on the Approvals page.
          </span>
        </span>
      </label>

      {create.error && <p className="text-sm text-red-700">{(create.error as Error).message}</p>}
      {created && (
        <p className="text-sm text-emerald-800">
          Created “{created}”. <Link href="/runs" className="underline">Start a run</Link>
        </p>
      )}
      <button type="submit" disabled={!ready || create.isPending}
        className="rounded-md bg-neutral-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">
        {create.isPending ? "Creating…" : "Create brief"}
      </button>
    </form>
  );
}

function Field({ id, label, hint, children }: { id: string; label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      {children}
      {hint && <p className="text-xs text-neutral-500">{hint}</p>}
    </div>
  );
}
