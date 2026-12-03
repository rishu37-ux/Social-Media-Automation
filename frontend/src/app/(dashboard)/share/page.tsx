"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Icon } from "@/components/icons";
import { api, type ShareKitPost, type ShareTarget } from "@/lib/api";
import { t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

const PLATFORM: Record<string, string> = { facebook: "Facebook", instagram: "Instagram", youtube: "YouTube" };

export default function SharePage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const targets = useQuery({ queryKey: ["share-targets", session.workspaceId], queryFn: client.shareTargets });
  const kit = useQuery({ queryKey: ["share-kit", session.workspaceId], queryFn: client.shareKit });

  return (
    <main className="page">
      <div>
        <p className="eyebrow">{t(lang, "ऑटोमेशन", "Automation")}</p>
        <h1 className="title mt-1">Share kit</h1>
        <p className="mt-1 max-w-3xl text-sm text-neutral-600">
          {t(lang, "आपकी अच्छी पोस्टें उन groups में share करने के लिए तैयार, जिनके आप सदस्य हैं। AI हर group के लिए अलग छोटा परिचय लिखता है; आप एक क्लिक में copy करके group खोलते हैं और post करते हैं।",
            "Your posts, ready to share in the groups you belong to. The AI writes a short, group-appropriate intro for each one; you copy it and open the group in one click.")}
        </p>
      </div>
      <p className="rounded-xl border border-gold-100 bg-gold-50 px-4 py-3 text-sm text-gold-700">
        <b>Why the last click is yours:</b> Facebook removed posting to groups from its API in 2024, and automatic posting into
        groups gets Pages flagged as spam. Sharing by a real member, with a genuine intro, is what groups allow and what grows reach.
        Your own other Pages can get shares automatically: switch on “Share to my other Pages” on the Agents page.
      </p>
      <div className="grid gap-4 lg:grid-cols-[1fr_1.6fr]">
        <Targets targets={targets.data ?? []} />
        <section className="flex flex-col gap-3" aria-labelledby="posts">
          <h2 id="posts" className="font-semibold text-ink">Recent posts</h2>
          {kit.isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
          {kit.data && !kit.data.length && (
            <p className="card p-5 text-sm text-neutral-500">No published posts in the last 14 days yet. Posts appear here once they go live.</p>
          )}
          {kit.data?.map((post) => <PostCard key={post.job_id} post={post} targets={targets.data ?? []} />)}
        </section>
      </div>
    </main>
  );
}

function Targets({ targets }: { targets: ShareTarget[] }) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [notes, setNotes] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["share-targets"] });
  const add = useMutation({
    mutationFn: () => client.addShareTarget({ name, url, kind: "group", notes }),
    onSuccess: () => { setName(""); setUrl(""); setNotes(""); refresh(); },
  });
  const remove = useMutation({ mutationFn: (id: string) => client.deleteShareTarget(id), onSuccess: refresh });
  const canEdit = session.workspace.role !== "viewer";
  return (
    <section className="card h-fit p-5" aria-labelledby="groups">
      <h2 id="groups" className="font-semibold text-ink">Your groups</h2>
      <p className="text-xs text-neutral-500">Groups you are a member of and where your posts fit the topic.</p>
      <ul className="mt-3 divide-y divide-[#efe7dc]">
        {targets.map((g) => (
          <li key={g.id} className="flex items-start gap-3 py-2.5">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ink text-gold-400"><Icon name="users" className="h-4 w-4" /></span>
            <div className="min-w-0 flex-1">
              <a href={g.url} target="_blank" rel="noreferrer" className="block truncate text-sm font-medium text-ink hover:underline">{g.name}</a>
              {g.notes && <p className="truncate text-xs text-neutral-500">{g.notes}</p>}
            </div>
            {canEdit && (
              <button type="button" className="text-xs text-brand-600 hover:underline" onClick={() => remove.mutate(g.id)}>Remove</button>
            )}
          </li>
        ))}
        {!targets.length && <li className="py-2 text-sm text-neutral-500">No groups yet.</li>}
      </ul>
      {canEdit && (
        <form className="mt-4 flex flex-col gap-2 border-t border-[#efe7dc] pt-4" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <input className="input" required placeholder="Group name" value={name} onChange={(e) => setName(e.target.value)} aria-label="Group name" />
          <input className="input" required type="url" placeholder="https://www.facebook.com/groups/…" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Group link" />
          <input className="input" placeholder="Group rules or audience (optional)" value={notes} onChange={(e) => setNotes(e.target.value)} aria-label="Notes" />
          <button type="submit" className="btn-primary" disabled={add.isPending}>{add.isPending ? "Adding…" : "Add group"}</button>
          {add.error && <p className="text-sm text-red-700">{(add.error as Error).message}</p>}
        </form>
      )}
    </section>
  );
}

function PostCard({ post, targets }: { post: ShareKitPost; targets: ShareTarget[] }) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["share-kit"] });
  const write = useMutation({ mutationFn: () => client.writeShareDrafts(post.job_id), onSuccess: refresh });
  const missing = targets.filter((g) => !post.drafts.some((d) => d.target_id === g.id)).length;
  const shared = post.drafts.filter((d) => d.shared_at).length;
  return (
    <article className="card p-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <a href={post.permalink} target="_blank" rel="noreferrer" className="font-medium text-ink hover:underline">{post.title}</a>
          <p className="text-xs text-neutral-500">
            {PLATFORM[post.platform]} · {post.format}{post.published_at && ` · ${new Date(post.published_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}`}
            {post.drafts.length > 0 && ` · shared in ${shared} of ${post.drafts.length}`}
          </p>
        </div>
        {targets.length > 0 && missing > 0 && session.workspace.role !== "viewer" && (
          <button type="button" className="btn-primary" disabled={write.isPending} onClick={() => write.mutate()}>
            <Icon name="pen" className="h-4 w-4" />{write.isPending ? "Writing…" : post.drafts.length ? `Write ${missing} more` : "Write intros"}
          </button>
        )}
      </div>
      {write.error && <p className="mt-2 text-sm text-red-700">{(write.error as Error).message}</p>}
      {post.drafts.length > 0 && (
        <ul className="mt-3 flex flex-col gap-2">
          {post.drafts.map((d) => {
            const g = targets.find((x) => x.id === d.target_id);
            return g ? <DraftRow key={d.id} draft={d} group={g} permalink={post.permalink} onDone={refresh} /> : null;
          })}
        </ul>
      )}
    </article>
  );
}

function DraftRow({ draft, group, permalink, onDone }: {
  draft: ShareKitPost["drafts"][number]; group: ShareTarget; permalink: string; onDone: () => void;
}) {
  const session = useStudioSession();
  const client = api(session);
  const [text, setText] = useState(draft.text);
  const [copied, setCopied] = useState(false);
  const save = useMutation({ mutationFn: () => client.editShareDraft(draft.id, text) });
  const done = useMutation({ mutationFn: () => client.markShared(draft.id), onSuccess: onDone });
  const copyAndOpen = async () => {
    if (text !== draft.text) save.mutate();
    try {
      await navigator.clipboard.writeText(`${text}\n${permalink}`);
      setCopied(true);
    } catch {
      /* clipboard blocked: the text box can be copied by hand */
    }
    window.open(group.url, "_blank", "noopener");
  };
  return (
    <li className={`rounded-xl p-3 ring-1 ${draft.shared_at ? "bg-emerald-50/60 ring-emerald-100" : "bg-[#fbf8f3] ring-[#efe7dc]"}`}>
      <p className="mb-1.5 flex items-center gap-2 text-xs font-medium text-ink">
        <Icon name="users" className="h-3.5 w-3.5 text-gold-600" />{group.name}
        {draft.shared_at && <span className="rounded-full bg-emerald-100 px-2 text-[11px] text-emerald-800">Shared ✓</span>}
      </p>
      <textarea className="input min-h-[64px] text-sm" value={text} onChange={(e) => setText(e.target.value)} aria-label={`Intro for ${group.name}`} />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button type="button" className="btn-primary px-3 py-1.5" onClick={copyAndOpen}>
          <Icon name="share" className="h-4 w-4" />{copied ? "Copied, group opened" : "Copy & open group"}
        </button>
        <a className="btn-outline px-3 py-1.5" target="_blank" rel="noreferrer"
          href={`https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(permalink)}`}>Facebook share dialog</a>
        {!draft.shared_at && (
          <button type="button" className="text-sm text-brand-600 hover:underline" disabled={done.isPending} onClick={() => done.mutate()}>
            Mark as shared
          </button>
        )}
      </div>
    </li>
  );
}
