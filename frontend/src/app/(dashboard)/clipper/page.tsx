"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";
import { api, type ClipJob } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

const STEPS: ClipJob["status"][] = ["queued", "fetching", "transcribing", "picking", "rendering", "done"];
const STEP_LABEL: Record<string, string> = {
  queued: "Waiting", fetching: "Reading the video", transcribing: "Getting the words", picking: "Finding moments",
  rendering: "Making reels", done: "Done", failed: "Failed",
};
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function ClipperPage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const jobs = useQuery({
    queryKey: ["clips", session.workspaceId],
    queryFn: client.clipJobs,
    refetchInterval: (q) => (q.state.data?.some((j) => !["done", "failed"].includes(j.status)) ? (DEMO ? 1500 : 5000) : false),
  });

  return (
    <main className="page">
      <div>
        <p className="eyebrow">{t(lang, "बनाएँ", "Create")}</p>
        <h1 className="title mt-1">Clipper</h1>
        <p className="mt-1 max-w-3xl text-sm text-neutral-600">
          {t(lang, "अपने लंबे वीडियो या live stream का link दें (या फ़ाइल upload करें)। AI सबसे अच्छे 15-60 सेकंड के पल ढूँढकर, captions के साथ खड़े reels बनाता है। हर reel आपकी मंज़ूरी के बाद ही छपती है।",
            "Give a link to your long video or live stream (or upload the file). The AI finds the best 15-60 second moments and makes vertical reels with captions. Every reel waits for your approval.")}
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1fr_1.3fr]">
        <ClipForm />
        <section className="flex flex-col gap-3" aria-labelledby="jobs">
          <h2 id="jobs" className="font-semibold text-ink">{t(lang, "आपके clipper jobs", "Your clipper jobs")}</h2>
          {jobs.isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
          {jobs.data && !jobs.data.length && (
            <p className="card p-5 text-sm text-neutral-500">{t(lang, "अभी कोई job नहीं। बाईं तरफ़ से शुरू करें।", "No jobs yet. Start one on the left.")}</p>
          )}
          {jobs.data?.map((j) => <JobCard key={j.id} job={j} />)}
        </section>
      </div>
    </main>
  );
}

function ClipForm() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const briefs = useQuery({ queryKey: ["briefs", session.workspaceId], queryFn: client.briefs });
  const [mode, setMode] = useState<"link" | "file">("link");
  const [briefId, setBriefId] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [maxClips, setMaxClips] = useState(5);
  const [maxMinutes, setMaxMinutes] = useState(60);
  const [rights, setRights] = useState(false);
  useEffect(() => { if (!briefId && briefs.data?.[0]) setBriefId(briefs.data[0].id); }, [briefs.data, briefId]);
  const start = useMutation({
    mutationFn: () => {
      if (mode === "link") return client.clipLink({ brief_id: briefId, url, max_clips: maxClips, max_minutes: maxMinutes, rights_confirmed: rights });
      const form = new FormData();
      form.set("file", file!);
      form.set("brief_id", briefId);
      form.set("max_clips", String(maxClips));
      form.set("max_minutes", String(maxMinutes));
      form.set("rights_confirmed", String(rights));
      return client.clipUpload(form);
    },
    onSuccess: () => { setUrl(""); setFile(null); setRights(false); qc.invalidateQueries({ queryKey: ["clips"] }); },
  });
  const ready = briefId && rights && (mode === "link" ? /^https?:\/\//.test(url) : !!file);
  if (briefs.data && !briefs.data.length)
    return <p className="card h-fit p-5 text-sm text-neutral-700">First <Link href="/briefs" className="underline">create a brief</Link> for the page the reels are for.</p>;
  return (
    <form className="card flex h-fit flex-col gap-4 p-5" onSubmit={(e) => { e.preventDefault(); if (ready) start.mutate(); }}>
      <div className="flex gap-1 rounded-lg bg-neutral-100 p-1 text-sm" role="tablist" aria-label="Source">
        {(["link", "file"] as const).map((m) => (
          <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
            className={`flex-1 rounded-md px-3 py-1.5 font-medium ${mode === m ? "bg-white text-ink shadow-card" : "text-neutral-600"}`}>
            {m === "link" ? "Video or live link" : "Upload a file"}
          </button>
        ))}
      </div>
      {mode === "link" ? (
        <label className="flex flex-col gap-1.5 text-sm font-medium">Link
          <input className="input" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.youtube.com/watch?v=…" />
          <span className="text-xs font-normal text-neutral-500">YouTube, Facebook and most video sites. A live stream is recorded from now for the time you set below.</span>
        </label>
      ) : (
        <label className="flex flex-col gap-1.5 text-sm font-medium">Video file
          <input className="input" type="file" accept="video/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <span className="text-xs font-normal text-neutral-500">Use this when a site blocks downloads from your server. Up to 4 GB.</span>
        </label>
      )}
      <label className="flex flex-col gap-1.5 text-sm font-medium">For which page
        <select className="input" value={briefId} onChange={(e) => setBriefId(e.target.value)}>
          {briefs.data?.map((b) => <option key={b.id} value={b.id}>{b.niche}</option>)}
        </select>
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className="flex flex-col gap-1.5 text-sm font-medium">Reels to make
          <input className="input" type="number" min={1} max={10} value={maxClips} onChange={(e) => setMaxClips(Math.min(10, Math.max(1, Number(e.target.value) || 1)))} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium">Minutes to read
          <input className="input" type="number" min={2} max={180} value={maxMinutes} onChange={(e) => setMaxMinutes(Math.min(180, Math.max(2, Number(e.target.value) || 2)))} />
        </label>
      </div>
      <label className="flex items-start gap-2 rounded-lg bg-gold-50 p-3 text-sm text-gold-700">
        <input type="checkbox" className="mt-0.5" checked={rights} onChange={(e) => setRights(e.target.checked)} />
        <span>I own this video or have the rights to post clips of it. Re-posting other people&apos;s videos breaks platform rules and can get your page restricted.</span>
      </label>
      <button type="submit" className="btn-primary" disabled={!ready || start.isPending}>
        <Icon name="film" className="h-4 w-4" />{start.isPending ? (mode === "file" ? "Uploading…" : "Starting…") : "Make reels"}
      </button>
      {start.error && <p className="text-sm text-red-700">{(start.error as Error).message}</p>}
    </form>
  );
}

function JobCard({ job }: { job: ClipJob }) {
  const step = job.status === "failed" ? -1 : STEPS.indexOf(job.status);
  return (
    <article className="card p-4">
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium text-ink">{job.source_title || job.source_url || "Your video"}</p>
          <p className="text-xs text-neutral-500">
            {new Date(job.created_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
            {" · "}{job.uploaded ? "Uploaded file" : "Link"} · up to {job.max_clips} reels, {job.max_minutes} min
          </p>
        </div>
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${job.status === "done" ? "bg-emerald-100 text-emerald-800" : job.status === "failed" ? "bg-red-100 text-red-800" : "bg-brand-50 text-brand-700"}`}>
          {STEP_LABEL[job.status]}
        </span>
      </div>
      {job.status !== "failed" && (
        <ol className="mt-3 grid grid-cols-6 gap-1" aria-label="Progress">
          {STEPS.map((s, i) => (
            <li key={s} title={STEP_LABEL[s]} className={`h-1.5 rounded-full ${i <= step ? "bg-gold-500" : "bg-neutral-200"} ${i === step && job.status !== "done" ? "animate-pulse" : ""}`} />
          ))}
        </ol>
      )}
      {job.progress && <p className="mt-2 text-sm text-neutral-700">{job.progress}</p>}
      {job.error && <p className="mt-2 text-sm text-red-700">{job.error}</p>}
      {job.clips.length > 0 && (
        <ul className="mt-3 flex flex-col gap-1.5">
          {job.clips.map((c) => (
            <li key={c.item_id} className="flex items-center gap-2 rounded-lg bg-[#fbf8f3] px-3 py-2 text-sm ring-1 ring-[#efe7dc]">
              <span className="tabular-nums text-xs text-neutral-500">{mmss(c.start)}–{mmss(c.end)}</span>
              <span className="min-w-0 flex-1 truncate text-ink">{c.title}</span>
              <span className="text-xs text-gold-700">{c.score}/10</span>
            </li>
          ))}
        </ul>
      )}
      {job.status === "done" && <Link href="/approvals" className="mt-3 inline-block text-sm font-medium text-brand-600 hover:underline">Review them in Approvals →</Link>}
    </article>
  );
}
