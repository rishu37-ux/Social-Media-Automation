"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, MOODS, type Mood, type MusicTrack } from "@/lib/api";
import { useStudioSession } from "@/lib/session";

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;

export default function MusicPage() {
  const session = useStudioSession();
  const client = api(session);
  const me = useQuery({ queryKey: ["me"], queryFn: client.me });
  const tracks = useQuery({ queryKey: ["music"], queryFn: client.music });
  const isAdmin = me.data?.is_admin ?? false;

  return (
    <main className="page">
      <div>
        <h1 className="title">Music</h1>
        <p className="text-sm text-neutral-500">
          Background music for reels and videos. Every track needs a licence that allows commercial use on Facebook,
          Instagram and YouTube. Without any tracks, videos use the voiceover alone.
        </p>
      </div>

      {isAdmin && <StarterPack />}

      <section className="flex flex-col gap-2" aria-label="Library">
        <h2 className="font-medium">Library {tracks.data ? `(${tracks.data.length})` : ""}</h2>
        {tracks.data?.length === 0 && (
          <p className="rounded-lg border border-dashed p-6 text-center text-sm text-neutral-500">
            No tracks yet.{isAdmin ? " Add one below." : ""}
          </p>
        )}
        <ul className="flex flex-col gap-2">
          {tracks.data?.map((t) => <TrackRow key={t.id} track={t} canDelete={isAdmin} />)}
        </ul>
      </section>

      {isAdmin ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <CommonsForm />
          <UploadForm />
        </div>
      ) : (
        me.data && <p className="text-sm text-neutral-500">The installation admin adds and removes tracks.</p>
      )}
    </main>
  );
}

function TrackRow({ track: t, canDelete }: { track: MusicTrack; canDelete: boolean }) {
  const session = useStudioSession();
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const remove = useMutation({
    mutationFn: () => api(session).deleteMusic(t.id),
    onSuccess: () => {
      qc.setQueryData<MusicTrack[]>(["music"], (old) => old?.filter((x) => x.id !== t.id));
      qc.invalidateQueries({ queryKey: ["music"] });
      qc.invalidateQueries({ queryKey: ["setup"] });
    },
  });
  return (
    <li className="flex flex-col gap-1 card p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{t.title}</span>
        {t.artist && <span className="text-neutral-500">{t.artist}</span>}
        <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-xs capitalize text-neutral-700">{t.mood}</span>
        <span className="text-xs tabular-nums text-neutral-500">{mmss(t.duration_s)}</span>
        {canDelete && !confirming && (
          <button type="button" onClick={() => setConfirming(true)} className="ml-auto rounded px-2 py-0.5 text-xs text-red-700 hover:bg-red-50">
            Remove
          </button>
        )}
        {canDelete && confirming && (
          <span className="ml-auto flex items-center gap-2 text-xs" role="alertdialog" aria-label={`Remove ${t.title}`}>
            Remove this track?
            <button type="button" onClick={() => remove.mutate()} className="rounded bg-red-700 px-2 py-0.5 text-white">Remove</button>
            <button type="button" onClick={() => setConfirming(false)} className="rounded border px-2 py-0.5">Cancel</button>
          </span>
        )}
      </div>
      <p className="text-xs text-neutral-600">
        <span className="font-medium">Licence:</span> {t.license}
        {" · "}
        {t.source_page ? <a href={t.source_page} target="_blank" rel="noreferrer" className="underline">{t.source}</a> : t.source}
      </p>
      {t.attribution && <p className="text-xs text-neutral-500">Credit added to captions: {t.attribution}</p>}
    </li>
  );
}

function MoodSelect({ id, value, onChange }: { id: string; value: Mood; onChange: (m: Mood) => void }) {
  return (
    <select id={id} className="input capitalize" value={value} onChange={(e) => onChange(e.target.value as Mood)}>
      {MOODS.map((m) => <option key={m} value={m}>{m}</option>)}
    </select>
  );
}

function CommonsForm() {
  const session = useStudioSession();
  const qc = useQueryClient();
  const [title, setTitle] = useState("");
  const [mood, setMood] = useState<Mood>("calm");
  const add = useMutation({
    mutationFn: () => api(session).addMusicFromCommons(title, mood),
    onSuccess: () => {
      setTitle("");
      qc.invalidateQueries({ queryKey: ["music"] });
      qc.invalidateQueries({ queryKey: ["setup"] });
    },
  });
  return (
    <form className="flex flex-col gap-3 card p-4"
      onSubmit={(e) => { e.preventDefault(); if (title.trim()) add.mutate(); }}>
      <h2 className="font-medium">Add from Wikimedia Commons</h2>
      <p className="text-sm text-neutral-500">
        Paste the file name from the track&apos;s Commons page (e.g. <code>File:Something.ogg</code>). Its licence is
        read from Commons: public domain, CC0 and CC BY are accepted; non-commercial, no-derivatives and share-alike
        tracks are refused before anything is downloaded.
      </p>
      <div className="grid gap-3 sm:grid-cols-[1fr_10rem]">
        <div className="flex flex-col gap-1">
          <label htmlFor="commons-title" className="text-sm font-medium">File name</label>
          <input id="commons-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)}
            placeholder="File:Example track.ogg" />
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor="commons-mood" className="text-sm font-medium">Mood</label>
          <MoodSelect id="commons-mood" value={mood} onChange={setMood} />
        </div>
      </div>
      {add.error && <p className="text-sm text-red-700">{(add.error as Error).message}</p>}
      {add.isSuccess && <p className="text-sm text-emerald-800" role="status">Added “{add.data.title}”.</p>}
      <button type="submit" disabled={!title.trim() || add.isPending}
        className="self-start rounded-md bg-neutral-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40">
        {add.isPending ? "Checking licence and adding…" : "Add track"}
      </button>
    </form>
  );
}

function UploadForm() {
  const session = useStudioSession();
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [fields, setFields] = useState({ title: "", artist: "", source: "", license: "", attribution: "", source_page: "" });
  const [mood, setMood] = useState<Mood>("energetic");
  const [fileName, setFileName] = useState("");
  const set = (k: keyof typeof fields) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setFields((f) => ({ ...f, [k]: e.target.value }));
  const ready = !!fileName && fields.title.trim() && fields.source.trim() && fields.license.trim();

  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.set("file", fileRef.current!.files![0]);
      for (const [k, v] of Object.entries(fields)) form.set(k, v);
      form.set("mood", mood);
      return api(session).uploadMusic(form);
    },
    onSuccess: () => {
      setFields({ title: "", artist: "", source: "", license: "", attribution: "", source_page: "" });
      setFileName("");
      if (fileRef.current) fileRef.current.value = "";
      qc.invalidateQueries({ queryKey: ["music"] });
      qc.invalidateQueries({ queryKey: ["setup"] });
    },
  });

  return (
    <form className="flex flex-col gap-3 card p-4"
      onSubmit={(e) => { e.preventDefault(); if (ready) upload.mutate(); }}>
      <h2 className="font-medium">Upload your own track</h2>
      <p className="text-sm text-neutral-500">
        For music you&apos;ve licensed elsewhere (e.g. a paid library). MP3, WAV, OGG or M4A up to 30 MB. Keep the
        licence details: they&apos;re your proof if a platform claims the track.
      </p>
      <div className="flex flex-col gap-1">
        <label htmlFor="up-file" className="text-sm font-medium">Audio file</label>
        <input id="up-file" ref={fileRef} type="file" accept="audio/*,.mp3,.wav,.ogg,.m4a" className="text-sm"
          onChange={(e) => setFileName(e.target.files?.[0]?.name ?? "")} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Text id="up-title" label="Title" value={fields.title} onChange={set("title")} />
        <Text id="up-artist" label="Artist (optional)" value={fields.artist} onChange={set("artist")} />
        <Text id="up-source" label="Where it's from" value={fields.source} onChange={set("source")} placeholder="Epidemic Sound" />
        <div className="flex flex-col gap-1">
          <label htmlFor="up-mood" className="text-sm font-medium">Mood</label>
          <MoodSelect id="up-mood" value={mood} onChange={setMood} />
        </div>
      </div>
      <Text id="up-license" label="Your licence" value={fields.license} onChange={set("license")}
        placeholder="e.g. Epidemic Sound Personal plan, licence ID 12345" />
      <Text id="up-attr" label="Credit to show in captions (if the licence needs one)" value={fields.attribution}
        onChange={set("attribution")} />
      <Text id="up-page" label="Track page URL (optional)" value={fields.source_page} onChange={set("source_page")} />
      {upload.error && <p className="text-sm text-red-700">{(upload.error as Error).message}</p>}
      {upload.isSuccess && <p className="text-sm text-emerald-800" role="status">Uploaded “{upload.data.title}”.</p>}
      <button type="submit" disabled={!ready || upload.isPending}
        className="self-start rounded-md bg-neutral-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40">
        {upload.isPending ? "Uploading…" : "Upload track"}
      </button>
    </form>
  );
}

function Text({ id, label, value, onChange, placeholder }: {
  id: string; label: string; value: string; placeholder?: string;
  onChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <input id={id} className="input" value={value} onChange={onChange} placeholder={placeholder} />
    </div>
  );
}

/** One click: free, licence-checked tracks for every mood from Wikimedia Commons (runs on the server). */
function StarterPack() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["music-starter"],
    queryFn: client.musicStarterStatus,
    refetchInterval: (q) => (["queued", "running"].includes(q.state.data?.state ?? "") ? 3000 : false),
  });
  const start = useMutation({
    mutationFn: () => client.musicStarterPack(2),
    onSuccess: (s) => qc.setQueryData(["music-starter"], s),
  });
  const s = status.data;
  const busy = s?.state === "queued" || s?.state === "running";
  const state = s?.state;
  useEffect(() => {
    if (state === "done") qc.invalidateQueries({ queryKey: ["music"] });
  }, [state, qc]);
  return (
    <section className="card flex flex-col gap-3 p-5 sm:flex-row sm:items-center" aria-labelledby="starter">
      <div className="flex-1">
        <h2 id="starter" className="font-semibold text-ink">Add free music automatically</h2>
        <p className="text-sm text-neutral-600">
          Finds 2 tracks for every mood on Wikimedia Commons and adds only those that are public domain, CC0 or CC BY
          (the credit is added to captions automatically). Share-alike, non-commercial and no-derivatives tracks are skipped.
        </p>
        {s && s.state !== "idle" && (
          <p role="status" className={`mt-2 text-sm ${s.state === "failed" ? "text-red-700" : "text-ink"}`}>
            {s.state === "queued" && "Starting…"}
            {s.state === "running" && `Checking ${s.checking ? `“${s.checking}”` : "tracks"} for ${s.mood ?? "…"}… ${s.added ?? 0} added so far. This can take several minutes.`}
            {s.state === "done" && `✓ Added ${s.added} tracks${s.skipped ? `; skipped ${s.skipped} that didn't pass` : ""}.`}
            {s.state === "failed" && `✕ ${s.error ?? "It didn't work"}. Try again later.`}
          </p>
        )}
      </div>
      <button type="button" className="btn-primary shrink-0" disabled={busy || start.isPending} onClick={() => start.mutate()}>
        {busy ? "Adding…" : "Add free tracks"}
      </button>
    </section>
  );
}

