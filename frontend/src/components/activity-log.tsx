"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ActivityEvent, type Actor } from "@/lib/api";
import { DEMO } from "@/lib/demo-flag";
import { type Lang, t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

const ACTOR: Record<Actor, { hi: string; en: string; cls: string; letter: string }> = {
  strategist: { hi: "Strategist (योजना)", en: "Strategist", cls: "bg-violet-100 text-violet-900", letter: "S" },
  creator: { hi: "Creator (लेखक)", en: "Creator", cls: "bg-blue-100 text-blue-900", letter: "C" },
  rules: { hi: "नियम-जाँच", en: "Rules check", cls: "bg-amber-100 text-amber-900", letter: "R" },
  renderer: { hi: "वीडियो/फ़ोटो", en: "Renderer", cls: "bg-sky-100 text-sky-900", letter: "V" },
  reviewer: { hi: "आप", en: "You", cls: "bg-neutral-900 text-white", letter: "✓" },
  publisher: { hi: "Publisher", en: "Publisher", cls: "bg-emerald-100 text-emerald-900", letter: "P" },
  platform: { hi: "Platform", en: "Platform", cls: "bg-emerald-600 text-white", letter: "↑" },
  system: { hi: "सिस्टम", en: "System", cls: "bg-neutral-200 text-neutral-800", letter: "·" },
};

const PLATFORM: Record<string, string> = { facebook: "Facebook", instagram: "Instagram", youtube: "YouTube" };
const FORMAT: Record<string, [string, string]> = {
  reel: ["रील", "reel"], video: ["लंबा वीडियो", "long video"], photo: ["फ़ोटो पोस्ट", "photo post"],
  text: ["टेक्स्ट पोस्ट", "text post"], story: ["स्टोरी", "story"],
  carousel: ["कैरोसेल", "carousel"],
};
const RULE: Record<string, [string, string]> = {
  engagement_bait_react: ["Like/React माँगना", "asking for likes"],
  engagement_bait_comment: ["तय शब्द कमेंट करवाना", "comment baiting"],
  engagement_bait_share: ["Share माँगना", "asking for shares"],
  engagement_bait_tag: ["Tag करवाना", "tag baiting"],
  engagement_bait_vote: ["Reaction से vote", "vote baiting"],
  banned_topic: ["मना किया विषय", "banned topic"],
  duplicate: ["पुरानी पोस्ट की नकल", "copy of an earlier post"],
  music_licence: ["म्यूज़िक का लाइसेंस नहीं", "music without a licence"],
  clickbait: ["Clickbait", "clickbait"],
  health_or_money_claim: ["सेहत/पैसे का दावा", "health or money claim"],
  hashtag_stuffing: ["बहुत ज़्यादा hashtags", "too many hashtags"],
};

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const plats = (list: string[] = []) => list.map((p) => PLATFORM[p] ?? p).join(", ");
const rules = (lang: Lang, issues: { code: string }[] = []) =>
  issues.map((i) => {
    const r = RULE[i.code] ?? (i.code.endsWith("_too_long") ? ["बहुत लंबा", "too long"] : [i.code, i.code]);
    return lang === "hi" ? r[0] : r[1];
  }).join(", ");

/** One line per event in the reader's language; unknown kinds fall back to the backend's English sentence. */
function describe(e: ActivityEvent, lang: Lang): string {
  const d = e.data ?? {};
  const pf = PLATFORM[d.platform] ?? d.platform;
  const fmt = FORMAT[d.format] ?? [d.format, d.format];
  switch (e.kind) {
    case "planned":
      return t(lang, `${plats(d.platforms)} के लिए ${fmt[0]} की योजना बनाई। वजह: ${d.why_now ?? ""}`,
        `Planned a ${fmt[1]} for ${plats(d.platforms)}. Why: ${d.why_now ?? ""}`);
    case "drafted":
      return t(lang, `ड्राफ़्ट ${d.draft} लिखा: “${d.title}”`, `Wrote draft ${d.draft}: “${d.title}”`);
    case "rules_passed":
      return t(lang, "नियमों की जाँच पास ✓", "Rules check passed ✓");
    case "rules_warned":
      return t(lang, `जाँच पास, पर चेतावनी: ${rules(lang, d.issues)}`, `Passed with warnings: ${rules(lang, d.issues)}`);
    case "rules_blocked":
      return t(lang, `जाँच में समस्या मिली: ${rules(lang, d.issues)}`, `Problems found: ${rules(lang, d.issues)}`);
    case "sent_back":
      return t(lang, `अपने-आप सुधार के लिए Creator को वापस भेजा (${d.attempt}/${d.max})`,
        `Sent back to the Creator to fix automatically (${d.attempt}/${d.max})`);
    case "rendered":
      if (d.media_type === "video")
        return t(lang, `${Math.round(d.duration_s)} सेकंड का वीडियो बना` + (d.music ? `, म्यूज़िक के साथ (${d.music_license})` : ", सिर्फ़ आवाज़ के साथ"),
          `Rendered a ${Math.round(d.duration_s)}-second video` + (d.music ? ` with music (${d.music_license})` : " with the voiceover only"));
      if (d.media_type === "image") return t(lang, "फ़ोटो तैयार हुई", "Made the image");
      if (d.media_type === "carousel") return t(lang, `${d.slides} slides तैयार हुईं`, `Made ${d.slides} carousel slides`);
      return t(lang, "टेक्स्ट पोस्ट: कुछ बनाना नहीं था", "Text post: nothing to render");
    case "review_requested":
      return d.blocked ? t(lang, "आपके review का इंतज़ार (समस्या ठीक होने तक approve नहीं हो सकता)", "Waiting for your review (can't be approved until fixed)")
        : t(lang, "आपके review का इंतज़ार", "Waiting for your review");
    case "auto_approved":
      return t(lang, "अपने-आप approve हुआ (brief में review बंद है)", "Approved automatically (the brief skips review)");
    case "decision":
      if (d.decision === "approved") return t(lang, "आपने approve किया", "You approved it");
      if (d.decision === "revise") return t(lang, `आपने बदलाव माँगे: ${d.notes ?? ""}`, `You asked for changes: ${d.notes ?? ""}`);
      return t(lang, "आपने reject किया", "You rejected it");
    case "publish_planned":
      return t(lang, "Captions तैयार: ", "Captions ready: ") +
        (d.posts ?? []).map((p: { platform: string; publish_at: string }) => `${PLATFORM[p.platform] ?? p.platform} ${when(p.publish_at)}`).join(" · ");
    case "queued":
      return t(lang, `${pf} के लिए लाइन में: तय समय (${when(d.publish_at)}) पर अपने-आप डलेगी`,
        `Queued for ${pf}: our scheduler posts it at ${when(d.publish_at)}`);
    case "scheduled":
      return t(lang, `${pf} पर schedule हो गई` + (d.publish_at ? ` (${when(d.publish_at)})` : ""),
        `Scheduled on ${pf}` + (d.publish_at ? ` for ${when(d.publish_at)}` : ""));
    case "published":
      return t(lang, `${pf} पर publish हो गई`, `Published on ${pf}`);
    case "went_live":
      return t(lang, `${pf} पर live हो गई`, `Went live on ${pf}`);
    case "publish_failed":
      return t(lang, `${pf} पर नहीं डल पाई: ${d.error}`, `Couldn't publish on ${pf}: ${d.error}`);
    case "platform_skipped":
      return t(lang, `${pf} छोड़ा गया: caption नियम तोड़ रहा था`, `Skipped ${pf}: its caption broke the rules`);
    case "failed":
      return t(lang, `गड़बड़ी: ${d.error}` + (d.retrying ? " (फिर से कोशिश होगी)" : ""),
        `Error: ${d.error}` + (d.retrying ? " (will retry)" : ""));
    default:
      return e.message;
  }
}

export function ActivityLog({ itemId }: { itemId: string }) {
  const session = useStudioSession();
  const [lang] = useLang();
  const q = useQuery({
    queryKey: ["activity", itemId],
    queryFn: () => api(session).activity(itemId),
    refetchInterval: DEMO ? 2_000 : 15_000,
    staleTime: 0,
  });
  if (q.isLoading) return <p className="py-2 text-xs text-neutral-500">{t(lang, "लोड हो रहा है…", "Loading…")}</p>;
  if (q.error) return <p className="py-2 text-xs text-red-700">{(q.error as Error).message}</p>;
  if (!q.data?.length)
    return <p className="py-2 text-xs text-neutral-500">{t(lang, "अभी कोई गतिविधि दर्ज नहीं है।", "No activity recorded yet.")}</p>;
  return (
    <ol className="relative ml-3 flex flex-col gap-3 border-l border-neutral-200 py-2 pl-5" aria-label={t(lang, "गतिविधि", "Activity")}>
      {q.data.map((e) => {
        const a = ACTOR[e.actor] ?? ACTOR.system;
        const link = e.data?.permalink as string | undefined;
        return (
          <li key={e.id} className="relative">
            <span aria-hidden className={`absolute -left-[31px] top-0 flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-bold ring-2 ring-white ${a.cls}`}>
              {a.letter}
            </span>
            <div className="flex flex-wrap items-baseline gap-x-2 text-xs text-neutral-500">
              <span className="font-medium text-neutral-800">{lang === "hi" ? a.hi : a.en}</span>
              <time dateTime={e.at}>{when(e.at)}</time>
            </div>
            <p className="text-sm">
              {describe(e, lang)}
              {link && <> · <a href={link} target="_blank" rel="noreferrer" className="text-brand-600 underline">{t(lang, "पोस्ट देखें", "open post")}</a></>}
            </p>
            {e.kind === "rules_blocked" && (e.data?.issues ?? []).some((i: { excerpt?: string }) => i.excerpt) && (
              <p className="text-xs text-red-800">
                {t(lang, "मिला: ", "Found: ")}
                {(e.data.issues as { excerpt?: string }[]).filter((i) => i.excerpt).map((i) => `“${i.excerpt}”`).join(", ")}
              </p>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** "Activity" toggle; the timeline (and its polling) only exists while open. */
export function ActivityToggle({ itemId }: { itemId: string }) {
  const [lang] = useLang();
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="text-xs font-medium text-brand-600 underline">
        {open ? t(lang, "गतिविधि छुपाएँ", "Hide activity") : t(lang, "गतिविधि देखें", "Activity")}
      </button>
      {open && <ActivityLog itemId={itemId} />}
    </div>
  );
}
