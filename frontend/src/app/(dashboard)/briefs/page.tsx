"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, FACEBOOK_ONLY_FORMATS, type Brief, type BriefInput, type Platform, type PostFormat, type SocialAccount } from "@/lib/api";
import { FORMATS } from "@/lib/formats";
import { useStudioSession } from "@/lib/session";

const PLATFORM_LABEL: Record<Platform, string> = { youtube: "YouTube", instagram: "Instagram", facebook: "Facebook" };
const LANGUAGES = [
  ["en", "English"], ["es", "Spanish"], ["pt-BR", "Portuguese (Brazil)"], ["fr", "French"], ["de", "German"],
  ["hi", "Hindi"],
] as const;

const EMPTY: BriefInput = {
  niche: "", audience: "", tone: "", language: "en", videos_per_run: 12, style_guide: "",
  banned_topics: [], formats: ["reel"], account_ids: [], auto_publish: false, timezone: "Asia/Kolkata",
};

export default function BriefsPage() {
  const session = useStudioSession();
  const client = api(session);
  const canEdit = session.workspace.role !== "viewer";
  const briefs = useQuery({ queryKey: ["briefs", session.workspaceId], queryFn: client.briefs });
  const accounts = useQuery({ queryKey: ["accounts", session.workspaceId], queryFn: client.accounts });
  const accountName = (id: string) => accounts.data?.find((a) => a.id === id)?.display_name ?? "Removed account";
  const [editing, setEditing] = useState<Brief | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  return (
    <main className="page">
      <div>
        <h1 className="title">Channel briefs</h1>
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
          {notice && (
            <p className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900" role="status">
              {notice}
            </p>
          )}
          {briefs.data?.map((b) => (
            <BriefCard key={b.id} brief={b} accountName={accountName} canEdit={canEdit}
              isEditing={editing?.id === b.id}
              onEdit={() => { setNotice(null); setEditing(b); }}
              onDeleted={() => {
                setNotice(`Deleted “${b.niche}”. Its past runs and analytics are kept.`);
                if (editing?.id === b.id) setEditing(null);
              }} />
          ))}
        </section>

        {canEdit && (
          <BriefForm key={editing?.id ?? "new"} editing={editing} accounts={accounts.data}
            accountsLoading={accounts.isLoading}
            onSaved={(brief, wasEdit) => {
              setNotice(wasEdit ? `Saved “${brief.niche}”.` : null);
              setEditing(null);
            }}
            onCancel={() => setEditing(null)} />
        )}
      </div>
    </main>
  );
}

function BriefCard({ brief, accountName, canEdit, isEditing, onEdit, onDeleted }: {
  brief: Brief;
  accountName: (id: string) => string;
  canEdit: boolean;
  isEditing: boolean;
  onEdit: () => void;
  onDeleted: () => void;
}) {
  const session = useStudioSession();
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const remove = useMutation({
    mutationFn: () => api(session).deleteBrief(brief.id),
    onSuccess: () => {
      // Drop the card right away instead of waiting for the refetch.
      qc.setQueryData<Brief[]>(["briefs", session.workspaceId], (old) => old?.filter((x) => x.id !== brief.id));
      onDeleted();
      qc.invalidateQueries({ queryKey: ["briefs", session.workspaceId] });
    },
  });

  return (
    <article className={`card p-4 ${isEditing ? "ring-2 ring-brand-500" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-medium">{brief.niche}</h2>
        {brief.auto_publish ? (
          brief.autopilot_active ? (
            <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">Autopilot on (earned)</span>
          ) : (
            <span className="rounded-full bg-gold-100 px-2 py-0.5 text-xs text-gold-700">Autopilot: earning trust</span>
          )
        ) : (
          <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-xs text-neutral-700">Review before publishing</span>
        )}
      </div>
      <TrustMeter brief={brief} />
      <dl className="mt-3 grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[8rem_minmax(0,1fr)]">
        {brief.audience && (<><dt className="text-neutral-500">Audience</dt><dd>{brief.audience}</dd></>)}
        {brief.tone && (<><dt className="text-neutral-500">Tone</dt><dd>{brief.tone}</dd></>)}
        <dt className="text-neutral-500">Formats</dt>
        <dd>{(brief.formats ?? ["reel"]).map((f) => FORMATS.find((x) => x.value === f)?.label ?? f).join(", ")}</dd>
        <dt className="text-neutral-500">Posts per run</dt>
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
      <PageBrain brief={brief} canEdit={canEdit} />
      {canEdit && !confirming && (
        <div className="mt-3 flex gap-2 border-t pt-3">
          <button type="button" onClick={onEdit} disabled={isEditing}
            className="rounded-md border px-3 py-1 text-sm disabled:opacity-50">
            {isEditing ? "Editing…" : "Edit"}
          </button>
          <button type="button" onClick={() => setConfirming(true)}
            className="rounded-md px-3 py-1 text-sm text-red-700 hover:bg-red-50">
            Delete
          </button>
        </div>
      )}
      {canEdit && confirming && (
        <div className="mt-3 flex flex-col gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm" role="alertdialog"
          aria-label={`Delete ${brief.niche}`}>
          <p className="text-red-900">
            Delete this brief? No new runs can start from it. Its past runs, videos and analytics are kept, and videos
            already scheduled still publish.
          </p>
          {remove.error && <p className="text-red-700">{(remove.error as Error).message}</p>}
          <div className="flex gap-2">
            <button type="button" onClick={() => remove.mutate()} disabled={remove.isPending}
              className="rounded-md bg-red-700 px-3 py-1 text-white disabled:opacity-50">
              {remove.isPending ? "Deleting…" : "Delete brief"}
            </button>
            <button type="button" onClick={() => setConfirming(false)} className="rounded-md border bg-white px-3 py-1">
              Cancel
            </button>
          </div>
        </div>
      )}
    </article>
  );
}

const toInput = (b: Brief): BriefInput => ({
  niche: b.niche, audience: b.audience ?? "", tone: b.tone ?? "", language: b.language,
  videos_per_run: b.videos_per_run, style_guide: b.style_guide ?? "", banned_topics: b.banned_topics,
  formats: b.formats?.length ? b.formats : ["reel"],
  account_ids: b.account_ids, auto_publish: b.auto_publish, timezone: b.timezone ?? "Asia/Kolkata",
});

function BriefForm({ editing, accounts, accountsLoading, onSaved, onCancel }: {
  editing: Brief | null;
  accounts?: SocialAccount[];
  accountsLoading: boolean;
  onSaved: (brief: Brief, wasEdit: boolean) => void;
  onCancel: () => void;
}) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [form, setForm] = useState<BriefInput>(editing ? toInput(editing) : EMPTY);
  const [topics, setTopics] = useState(editing ? editing.banned_topics.join(", ") : "");
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (!editing) return;
    ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    ref.current?.querySelector<HTMLInputElement>("#brief-niche")?.focus({ preventScroll: true });
  }, [editing]);
  const [created, setCreated] = useState<string | null>(null);
  const set = <K extends keyof BriefInput>(k: K, v: BriefInput[K]) => setForm((f) => ({ ...f, [k]: v }));

  const usable = accounts?.filter((a) => a.status === "active") ?? [];
  const chosen = usable.filter((a) => form.account_ids.includes(a.id));
  const leftOut = accounts ? form.account_ids.filter((id) => !usable.some((a) => a.id === id)).length : 0;
  const duplicatePlatform = chosen.find((a, i) => chosen.findIndex((b) => b.platform === a.platform) !== i);
  const parsedTopics = topics.split(",").map((t) => t.trim()).filter(Boolean);
  const facebookOnly = form.formats.filter((f) => FACEBOOK_ONLY_FORMATS.includes(f));
  const needsFacebook = facebookOnly.length > 0 && !chosen.some((a) => a.platform === "facebook");
  const ready =
    form.niche.trim().length >= 3 && form.audience.trim().length >= 3 && form.tone.trim().length >= 2 &&
    chosen.length > 0 && !duplicatePlatform && form.formats.length > 0 && !needsFacebook;
  const toggleFormat = (f: PostFormat) =>
    set("formats", form.formats.includes(f) ? form.formats.filter((x) => x !== f) : [...form.formats, f]);

  const save = useMutation({
    mutationFn: () => {
      const input = { ...form, account_ids: chosen.map((a) => a.id), banned_topics: parsedTopics };
      return editing ? client.updateBrief(editing.id, input) : client.createBrief(input);
    },
    onSuccess: (brief) => {
      qc.invalidateQueries({ queryKey: ["briefs", session.workspaceId] });
      if (editing) return onSaved(brief, true);
      onSaved(brief, false);
      setCreated(brief.niche);
      setForm(EMPTY);
      setTopics("");
    },
  });

  const toggleAccount = (id: string) =>
    set("account_ids", form.account_ids.includes(id) ? form.account_ids.filter((x) => x !== id) : [...form.account_ids, id]);

  return (
    <form
      ref={ref}
      className={`flex scroll-mt-24 flex-col gap-4 card p-4 ${editing ? "ring-2 ring-brand-500" : ""}`}
      onSubmit={(e) => {
        e.preventDefault();
        setCreated(null);
        if (ready) save.mutate();
      }}
    >
      <h2 className="font-medium">{editing ? `Edit “${editing.niche}”` : "New brief"}</h2>
      {editing && (
        <p className="-mt-2 text-xs text-neutral-500">
          Changes apply to new runs. Account and review changes also apply to videos from earlier runs that haven't
          published yet.
        </p>
      )}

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

      <Field id="brief-tz" label="Audience timezone">
        <select id="brief-tz" value={form.timezone ?? "Asia/Kolkata"} onChange={(e) => set("timezone", e.target.value)} className="input">
          {timezones(form.timezone).map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
        </select>
        <span className="text-xs text-neutral-500">Posts go out at this audience&apos;s peak hours. <a href="/timing" className="underline">See best times</a></span>
      </Field>

      <div className="grid grid-cols-2 gap-3">
        <Field id="brief-language" label="Language">
          <select id="brief-language" value={form.language} onChange={(e) => set("language", e.target.value)} className="input">
            {LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>
        </Field>
        <Field id="brief-count" label="Posts per run">
          <input id="brief-count" type="number" min={1} max={40} value={form.videos_per_run}
            onChange={(e) => set("videos_per_run", Math.min(40, Math.max(1, Number(e.target.value) || 1)))} className="input" />
        </Field>
      </div>

      <fieldset className="flex flex-col gap-1.5">
        <legend className="mb-1 text-sm font-medium">Formats</legend>
        {FORMATS.map((f) => (
          <label key={f.value} className="flex items-start gap-2 text-sm">
            <input id={`brief-format-${f.value}`} type="checkbox" className="mt-0.5"
              checked={form.formats.includes(f.value)} onChange={() => toggleFormat(f.value)} />
            <span>
              <span className="font-medium">{f.label}</span>
              <span className="block text-xs text-neutral-500">{f.hint}</span>
            </span>
          </label>
        ))}
        {form.formats.length === 0 && <p className="text-sm text-red-700">Pick at least one format.</p>}
      </fieldset>

      <fieldset className="flex flex-col gap-1.5">
        <legend className="mb-1 text-sm font-medium">Publish to</legend>
        {accountsLoading && <p className="text-sm text-neutral-500">Loading accounts…</p>}
        {!accountsLoading && usable.length === 0 && (
          <p className="text-sm text-neutral-600">
            No connected accounts. <Link href="/accounts" className="text-brand-600 underline">Connect one</Link> first.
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
        {leftOut > 0 && (
          <p className="text-sm text-amber-800">
            {leftOut} previously selected account{leftOut > 1 ? "s" : ""} need{leftOut > 1 ? "" : "s"} reconnecting or
            no longer exist{leftOut > 1 ? "" : "s"}, so {leftOut > 1 ? "they're" : "it's"} left out.
          </p>
        )}
        {needsFacebook && (
          <p className="text-sm text-red-700">
            {facebookOnly.map((f) => FORMATS.find((x) => x.value === f)?.label).join(", ")} publish to Facebook:
            select a Facebook Page.
          </p>
        )}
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

      {save.error && <p className="text-sm text-red-700">{(save.error as Error).message}</p>}
      {created && (
        <p className="text-sm text-emerald-800">
          Created “{created}”. <Link href="/runs" className="underline">Start a run</Link>
        </p>
      )}
      <div className="flex gap-2">
        <button type="submit" disabled={!ready || save.isPending}
          className="flex-1 rounded-md bg-neutral-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">
          {save.isPending ? "Saving…" : editing ? "Save changes" : "Create brief"}
        </button>
        {editing && (
          <button type="button" onClick={onCancel} className="rounded-md border px-3 py-2 text-sm">
            Cancel
          </button>
        )}
      </div>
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

const COMMON_TIMEZONES = ["Asia/Kolkata", "Asia/Dubai", "Asia/Karachi", "Asia/Dhaka", "Asia/Kathmandu", "Asia/Singapore",
  "Europe/London", "Europe/Berlin", "America/New_York", "America/Chicago", "America/Los_Angeles", "Australia/Sydney", "UTC"];

/** Common audience timezones, plus this browser's and the brief's current one. */
function timezones(current?: string): string[] {
  let local = "UTC";
  try {
    local = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    /* keep UTC */
  }
  return [...new Set([current, local, ...COMMON_TIMEZONES].filter(Boolean) as string[])];
}

/** Earned autopilot: approvals in a row toward unlocking "publish without review". */
function TrustMeter({ brief }: { brief: Brief }) {
  const need = brief.autopilot_unlock ?? 10;
  const streak = Math.min(brief.approval_streak ?? 0, need);
  return (
    <div className="mt-3 rounded-lg bg-[#fbf8f3] p-3 ring-1 ring-[#efe7dc]">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-ink">Approvals in a row</span>
        <span className="tabular-nums text-neutral-600">{brief.approval_streak ?? 0} / {need}</span>
      </div>
      <div className="mt-1.5 flex gap-1" aria-hidden>
        {Array.from({ length: need }, (_, i) => (
          <span key={i} className={`h-1.5 flex-1 rounded-full ${i < streak ? "bg-gold-500" : "bg-neutral-200"}`} />
        ))}
      </div>
      <p className="mt-1.5 text-xs text-neutral-500">
        {brief.autopilot_active
          ? "Earned: posts publish without waiting for review. A change request, rejection or rules-check block pauses it."
          : brief.auto_publish
            ? `Publishing without review starts after ${need} approvals in a row; until then every post asks you first.`
            : `Turn on "Publish without review" in Edit; it starts once this page has ${need} approvals in a row.`}
      </p>
    </div>
  );
}

/** The page's brain: lessons from your feedback that the agents follow. */
function PageBrain({ brief, canEdit }: { brief: Brief; canEdit: boolean }) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["briefs", session.workspaceId] });
  const add = useMutation({ mutationFn: () => client.addLesson(brief.id, text.trim()), onSuccess: () => { setText(""); refresh(); } });
  const remove = useMutation({ mutationFn: (id: string) => client.deleteLesson(brief.id, id), onSuccess: refresh });
  const lessons = brief.lessons ?? [];
  return (
    <details className="mt-3 rounded-lg p-3 ring-1 ring-[#efe7dc]" open={lessons.length > 0}>
      <summary className="cursor-pointer text-xs font-medium text-ink">
        Page brain · {lessons.length} lesson{lessons.length === 1 ? "" : "s"}
      </summary>
      <p className="mt-1 text-xs text-neutral-500">
        When you ask for changes or reject a post with a note, the note becomes a lesson. The Strategist and Creator follow
        these for every new post on this page.
      </p>
      <ul className="mt-2 flex flex-col gap-1.5">
        {lessons.map((l) => (
          <li key={l.id} className="flex items-start gap-2 text-sm">
            <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-gold-500" />
            <span className="flex-1">{l.text} <span className="text-xs text-neutral-400">· {l.source === "you" ? "added by you" : "from your feedback"}</span></span>
            {canEdit && (
              <button type="button" className="text-xs text-brand-600 hover:underline" onClick={() => remove.mutate(l.id)}
                aria-label={`Remove lesson: ${l.text}`}>Remove</button>
            )}
          </li>
        ))}
      </ul>
      {canEdit && (
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim().length >= 3) add.mutate(); }}>
          <input className="input" value={text} onChange={(e) => setText(e.target.value)} maxLength={300}
            placeholder="Teach a rule, e.g. Always end with a question" aria-label="New lesson" />
          <button type="submit" className="btn-outline shrink-0" disabled={text.trim().length < 3 || add.isPending}>Add</button>
        </form>
      )}
    </details>
  );
}

