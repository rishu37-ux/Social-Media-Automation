"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Brief, type Platform, type PostFormat, type SetupStatus, type SettingsGroup, type SocialAccount } from "@/lib/api";
import { AIModelSettings, VisualSettings } from "@/components/ai-settings";
import { type Lang, t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

/**
 * Start guide: pick a platform, then one step at a time in plain language.
 * Every step detects on its own when it's done (from the setup checklist,
 * saved keys, connected accounts, briefs and goals), so the next one opens.
 */

const PLATFORMS: { id: Platform; name: string; color: string }[] = [
  { id: "facebook", name: "Facebook", color: "#00b894" },
  { id: "instagram", name: "Instagram", color: "#f47230" },
  { id: "youtube", name: "YouTube", color: "#257de0" },
];
const FORMATS_FOR: Record<Platform, PostFormat[]> = {
  facebook: ["reel", "photo", "text", "story", "video", "carousel"],
  instagram: ["reel", "carousel"],
  youtube: ["reel"],
};
const PLATFORM_KEY = "studio:start-platform";
const MANUAL_KEY = "studio:start-manual";

type StepId = "ai" | "storage" | "pexels" | "ig_pro" | "meta_app" | "google_app" | "connect" | "brief" | "goal" | "go";

function stepsFor(p: Platform): StepId[] {
  const common: StepId[] = ["ai", "storage", "pexels"];
  if (p === "facebook") return [...common, "meta_app", "connect", "brief", "goal", "go"];
  if (p === "instagram") return [...common, "ig_pro", "meta_app", "connect", "brief", "goal", "go"];
  return [...common, "google_app", "connect", "brief", "goal", "go"];
}

function readJSON<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}
function writeJSON(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* not remembered */
  }
}

export default function StartPage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const [platform, setPlatform] = useState<Platform | null>(null);
  const [manual, setManual] = useState<Record<string, boolean>>({});
  const [openStep, setOpenStep] = useState<StepId | null>(null);
  useEffect(() => {
    setPlatform(readJSON<Platform | null>(PLATFORM_KEY, null));
    setManual(readJSON(MANUAL_KEY, {}));
  }, []);

  const setup = useQuery({ queryKey: ["setup", session.workspaceId], queryFn: client.setup });
  const isAdmin = setup.data?.is_admin ?? false;
  const settings = useQuery({ queryKey: ["settings"], queryFn: client.settings, enabled: isAdmin });
  const accounts = useQuery({ queryKey: ["accounts", session.workspaceId], queryFn: client.accounts });
  const briefs = useQuery({ queryKey: ["briefs", session.workspaceId], queryFn: client.briefs });
  const goals = useQuery({ queryKey: ["goals", session.workspaceId], queryFn: client.goals });

  const choose = (p: Platform) => {
    setPlatform(p);
    setOpenStep(null);
    writeJSON(PLATFORM_KEY, p);
  };
  const markManual = (k: string, v: boolean) => {
    const next = { ...manual, [k]: v };
    setManual(next);
    writeJSON(MANUAL_KEY, next);
  };

  const loading = setup.isLoading || accounts.isLoading || briefs.isLoading || goals.isLoading;
  const account = platform ? accounts.data?.find((a) => a.platform === platform && a.status === "active") : undefined;
  const brief = platform ? briefs.data?.find((b) => b.platforms.includes(platform)) : undefined;
  const done = (id: StepId): boolean => {
    const step = (k: string) => !!setup.data?.steps.find((s) => s.id === k)?.done;
    switch (id) {
      case "ai": return step("ai");
      case "storage": return step("storage");
      case "pexels": return step("pexels");
      case "meta_app": return step("meta_app");
      case "google_app": return !!settings.data?.find((g) => g.group === "google")?.fields.every((f) => f.source !== "none");
      case "ig_pro": return !!manual.ig_pro || !!account;
      case "connect": return !!account;
      case "brief": return !!brief;
      case "goal": return !!account && !!goals.data?.some((g) => g.account.id === account.id);
      case "go": return !!manual[`go_${platform}`];
    }
  };
  const steps = platform ? stepsFor(platform) : [];
  const firstOpen = steps.find((s) => !done(s)) ?? null;
  const current = openStep ?? firstOpen;
  const doneCount = steps.filter(done).length;

  return (
    <main className="page mx-auto w-full max-w-3xl">
      <div>
        <h1 className="title">{t(lang, "शुरू करें", "Get started")}</h1>
        <p className="mt-1 text-base text-neutral-600">
          {t(lang, "आप कहाँ पोस्ट करना चाहते हैं? एक चुनें। हम एक-एक कदम बताएँगे।",
            "Where do you want to post? Pick one. We'll guide you one step at a time.")}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3" role="radiogroup" aria-label={t(lang, "प्लेटफ़ॉर्म", "Platform")}>
        {PLATFORMS.map((p) => {
          const connected = accounts.data?.some((a) => a.platform === p.id && a.status === "active");
          const selected = platform === p.id;
          return (
            <button key={p.id} type="button" role="radio" aria-checked={selected} onClick={() => choose(p.id)}
              className={`flex items-center gap-3 rounded-xl border-2 bg-white p-4 text-left transition ${selected ? "border-neutral-900 shadow-md" : "border-neutral-200 hover:border-neutral-400"}`}>
              <span aria-hidden className="h-10 w-10 shrink-0 rounded-full" style={{ background: p.color }} />
              <span className="flex flex-col">
                <span className="text-lg font-semibold">{p.name}</span>
                <span className="text-sm text-neutral-500">
                  {connected ? t(lang, "✓ जुड़ा हुआ है", "✓ Connected") : t(lang, "यहाँ पोस्ट करें", "Post here")}
                </span>
              </span>
            </button>
          );
        })}
      </div>

      {platform && loading && <p className="text-base text-neutral-500">{t(lang, "लोड हो रहा है…", "Loading…")}</p>}
      {platform && !loading && (
        <>
          <div className="flex items-center gap-3">
            <div className="h-3 flex-1 rounded-full bg-neutral-200" aria-hidden>
              <div className="h-3 rounded-full bg-emerald-500 transition-all" style={{ width: `${(doneCount / steps.length) * 100}%` }} />
            </div>
            <span className="text-sm font-medium tabular-nums">
              {t(lang, `${steps.length} में से ${doneCount} कदम पूरे`, `${doneCount} of ${steps.length} steps done`)}
            </span>
          </div>

          {firstOpen === null && (
            <div className="rounded-xl border-2 border-emerald-500 bg-emerald-50 p-5 text-base">
              <p className="text-lg font-semibold text-emerald-900">{t(lang, "सब तैयार है! 🎉", "All set! 🎉")}</p>
              <p className="mt-1 text-emerald-900">
                {t(lang, "आपकी पोस्टें बन रही हैं। उन्हें यहाँ देखें:", "Your posts are being made. Follow them here:")}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <BigLink href="/runs">{t(lang, "पोस्टें बनती हुई देखें", "Watch posts being made")}</BigLink>
                <BigLink href="/approvals" light>{t(lang, "पोस्ट approve करें", "Approve posts")}</BigLink>
                <BigLink href="/funnels" light>{t(lang, "नतीजे देखें", "See results")}</BigLink>
              </div>
            </div>
          )}

          <ol className="flex flex-col gap-3">
            {steps.map((id, i) => (
              <StepCard key={id} n={i + 1} id={id} lang={lang} done={done(id)} open={current === id}
                onOpen={() => setOpenStep(current === id ? null : id)}>
                <StepBody id={id} lang={lang} platform={platform} isAdmin={isAdmin} setup={setup.data}
                  settings={settings.data} account={account} brief={brief}
                  onManual={(v) => markManual(id === "go" ? `go_${platform}` : id, v)} onNext={() => setOpenStep(null)} />
              </StepCard>
            ))}
          </ol>

          <p className="text-sm text-neutral-500">
            {t(lang, "वीडियो को और अच्छा बनाने के लिए बाद में: ", "Later, for better videos: ")}
            <Link href="/ai#voice" className="underline">{t(lang, "आवाज़ चुनें (मुफ़्त या ElevenLabs)", "choose a voice (free or ElevenLabs)")}</Link>
            {" · "}
            <Link href="/music" className="underline">{t(lang, "background म्यूज़िक", "background music")}</Link>
          </p>
        </>
      )}
    </main>
  );
}

const TITLES: Record<StepId, [string, string]> = {
  ai: ["AI चुनें और उसकी चाबी डालें", "Choose an AI and add its key"],
  storage: ["वीडियो रखने की जगह जोड़ें", "Connect storage for your videos"],
  pexels: ["मुफ़्त फ़ोटो/वीडियो की चाबी (Pexels या Pixabay)", "Free photos & videos key (Pexels or Pixabay)"],
  ig_pro: ["Instagram को Professional account बनाएँ", "Make Instagram a professional account"],
  meta_app: ["Facebook developer app बनाएँ", "Create a Facebook developer app"],
  google_app: ["Google (YouTube) की अनुमति सेट करें", "Set up Google (YouTube) access"],
  connect: ["अपना account जोड़ें", "Connect your account"],
  brief: ["बताइए आपका पेज किस बारे में है", "Say what your page is about"],
  goal: ["Views का लक्ष्य रखें", "Set a views goal"],
  go: ["पहली पोस्टें बनाना शुरू करें", "Start making your first posts"],
};

function StepCard({ n, id, lang, done, open, onOpen, children }: {
  n: number; id: StepId; lang: Lang; done: boolean; open: boolean; onOpen: () => void; children: React.ReactNode;
}) {
  return (
    <li className={`rounded-xl border-2 bg-white ${open ? "border-neutral-900" : "border-neutral-200"}`}>
      <button type="button" onClick={onOpen} aria-expanded={open} className="flex w-full items-center gap-3 p-4 text-left">
        <span aria-hidden className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-base font-bold ${done ? "bg-emerald-500 text-white" : open ? "bg-neutral-900 text-white" : "bg-neutral-200 text-neutral-600"}`}>
          {done ? "✓" : n}
        </span>
        <span className={`flex-1 text-base font-medium ${done && !open ? "text-neutral-500" : ""}`}>{t(lang, ...TITLES[id])}</span>
        <span className="text-sm text-neutral-500">{done ? t(lang, "हो गया", "Done") : open ? "" : t(lang, "खोलें", "Open")}</span>
      </button>
      {open && <div className="border-t px-4 pb-4 pt-3 text-base">{children}</div>}
    </li>
  );
}

function StepBody({ id, lang, platform, isAdmin, setup, settings, account, brief, onManual, onNext }: {
  id: StepId; lang: Lang; platform: Platform; isAdmin: boolean; setup?: SetupStatus; settings?: SettingsGroup[];
  account?: SocialAccount; brief?: Brief; onManual: (v: boolean) => void; onNext: () => void;
}) {
  const needsAdmin = ["ai", "storage", "pexels", "meta_app", "google_app"].includes(id);
  if (needsAdmin && !isAdmin)
    return <p>{t(lang, "यह कदम इस portal का admin (जिसने सबसे पहले login किया) करेगा।", "The portal's admin (the first person who signed in) does this step.")}</p>;
  switch (id) {
    case "ai":
      return (
        <>
          <Why lang={lang} hi="यह AI है जो आपकी पोस्टें सोचता और लिखता है। कोई भी चुनें: Claude, ChatGPT, Gemini… Gemini और Groq मुफ़्त में भी चलते हैं।"
            en="This is the AI that plans and writes your posts. Pick any: Claude, ChatGPT, Gemini… Gemini and Groq also have free tiers." />
          <Steps lang={lang} items={[
            [<>नीचे एक AI चुनें</>, <>Pick an AI below</>],
            [<><b>चाबी यहाँ से लें ↗</b> दबाकर उसकी साइट पर key बनाएँ</>, <>Press <b>Get a key ↗</b> and create a key on its site</>],
            [<>Key paste करें, फिर <b>सेव करें और जाँचें</b></>, <>Paste the key, then <b>Save and check</b></>],
          ]} />
          <AIModelSettings compact onDone={onNext} />
        </>
      );
    case "storage":
      return (
        <>
          <Why lang={lang} hi="बने हुए वीडियो और फ़ोटो रखने की जगह। Facebook और Instagram इन्हें internet से लेते हैं।"
            en="Where finished videos and photos are kept. Facebook and Instagram fetch them over the internet." />
          {setup?.storage?.backend === "local" && (
            <div className={`mb-4 rounded-lg p-3 text-sm ${setup.storage.public ? "bg-emerald-50 text-emerald-900" : "bg-gold-50 text-gold-700"}`}>
              {setup.storage.public
                ? t(lang, `✓ Media इसी server पर रखा जा रहा है (${setup.storage.public_base_url})। कुछ नहीं करना है।`,
                  `✓ Media is kept on this server (${setup.storage.public_base_url}). Nothing to do.`)
                : t(lang, "अभी media इसी computer पर रखा जा रहा है। Publish करने के लिए server internet पर होना चाहिए (.env में PUBLIC_BASE_URL को उसका https पता दें), या नीचे Cloudflare R2 जोड़ें (मुफ़्त शुरुआत)।",
                  "Media is kept on this computer for now. To publish, the server must be on the internet (set PUBLIC_BASE_URL in .env to its https address), or add Cloudflare R2 below (free to start).")}
            </div>
          )}
          <p className="mb-2 font-medium">{t(lang, "Cloudflare R2 जोड़ें (वैकल्पिक)", "Add Cloudflare R2 (optional)")}</p>
          <Steps lang={lang} items={[
            [<>Cloudflare में login करें, बाएँ menu में <b>R2</b> खोलें</>, <>Log in to Cloudflare and open <b>R2</b> in the left menu</>],
            [<><b>Create bucket</b> दबाएँ, कोई नाम दें (जैसे <code>my-posts</code>)</>, <>Click <b>Create bucket</b> and name it (e.g. <code>my-posts</code>)</>],
            [<><b>Manage R2 API Tokens</b> → <b>Create API token</b> → permission <b>Object Read &amp; Write</b></>, <><b>Manage R2 API Tokens</b> → <b>Create API token</b> → permission <b>Object Read &amp; Write</b></>],
            [<>जो 3 चीज़ें दिखें (Access Key ID, Secret, और endpoint वाला link) नीचे डालें</>, <>Paste the 3 things it shows (Access Key ID, Secret, and the endpoint link) below</>],
          ]} />
          <OpenSite href="https://dash.cloudflare.com/?to=/:account/r2" lang={lang} />
          <KeyForm group="storage" lang={lang} extra={{ s3_region: "auto" }} onDone={onNext} fields={[
            ["s3_bucket", t(lang, "Bucket का नाम", "Bucket name"), false],
            ["s3_endpoint_url", t(lang, "Endpoint link (https://…r2.cloudflarestorage.com)", "Endpoint link (https://…r2.cloudflarestorage.com)"), false],
            ["aws_access_key_id", "Access Key ID", true],
            ["aws_secret_access_key", "Secret Access Key", true],
          ]} />
        </>
      );
    case "pexels":
      return (
        <>
          <Why lang={lang} hi="Pexels और Pixabay से मुफ़्त और कानूनी फ़ोटो/वीडियो मिलते हैं, जो आपकी पोस्ट के पीछे लगते हैं। एक काफ़ी है, दोनों हों तो और अच्छा।"
            en="Pexels and Pixabay give free, legal photos and videos used in your posts. One is enough; both is better." />
          <Steps lang={lang} items={[
            [<><b>मुफ़्त चाबी लें ↗</b> दबाकर मुफ़्त account बनाएँ</>, <>Press <b>Get a free key ↗</b> and create a free account</>],
            [<>API key copy करें, नीचे डालें और <b>सेव करें और जाँचें</b></>, <>Copy the API key, paste it below and <b>Save and check</b></>],
          ]} />
          <VisualSettings />
        </>
      );
    case "ig_pro":
      return (
        <>
          <Why lang={lang} hi="Instagram पर अपने-आप पोस्ट सिर्फ़ Professional (Creator या Business) account पर हो सकती है, और वह आपके Facebook Page से जुड़ा होना चाहिए।"
            en="Automatic posting only works for a Professional (Creator or Business) Instagram account that's linked to your Facebook Page." />
          <Steps lang={lang} items={[
            [<>Instagram app खोलें → अपनी profile → ☰ menu → <b>Settings</b></>, <>Open the Instagram app → your profile → ☰ menu → <b>Settings</b></>],
            [<><b>Account type and tools</b> → <b>Switch to professional account</b> → Creator या Business चुनें</>, <><b>Account type and tools</b> → <b>Switch to professional account</b> → choose Creator or Business</>],
            [<>अपने Facebook Page पर जाएँ → <b>Settings</b> → <b>Linked accounts</b> → Instagram जोड़ें</>, <>On your Facebook Page → <b>Settings</b> → <b>Linked accounts</b> → connect Instagram</>],
          ]} />
          <DoneButton lang={lang} onClick={() => { onManual(true); onNext(); }} />
        </>
      );
    case "meta_app":
      return (
        <>
          <Why lang={lang} hi="Facebook की तरफ़ से अनुमति लेने के लिए एक छोटा 'app' बनाना पड़ता है। यह एक बार का काम है। अपने पेज के लिए किसी review की ज़रूरत नहीं।"
            en="Facebook needs a small 'app' to give permission. It's a one-time job, and no review is needed for your own Page." />
          <Steps lang={lang} items={[
            [<>नीचे बटन से Facebook developers खोलें → <b>Create App</b> → type <b>Business</b></>, <>Open Facebook developers below → <b>Create App</b> → type <b>Business</b></>],
            [<><b>Facebook Login for Business</b> जोड़ें</>, <>Add <b>Facebook Login for Business</b></>],
            [<>उसकी Settings में <b>Valid OAuth Redirect URIs</b> में यह link डालें:</>, <>In its settings, paste this link under <b>Valid OAuth Redirect URIs</b>:</>],
            [<><b>App settings → Basic</b> से <b>App ID</b> और <b>App secret</b> नीचे डालें</>, <>From <b>App settings → Basic</b>, paste the <b>App ID</b> and <b>App secret</b> below</>],
          ]} />
          {setup?.redirect_urls.meta && <Copy value={setup.redirect_urls.meta} lang={lang} />}
          <OpenSite href="https://developers.facebook.com/apps/" lang={lang} />
          <KeyForm group="meta" lang={lang} onDone={onNext} fields={[["meta_app_id", "App ID", false], ["meta_app_secret", "App secret", true]]} />
        </>
      );
    case "google_app":
      return (
        <>
          <Why lang={lang} hi="YouTube पर अपलोड के लिए Google से अनुमति चाहिए। यह एक बार का काम है।" en="YouTube uploads need permission from Google. It's a one-time job." />
          <Steps lang={lang} items={[
            [<>Google Cloud खोलें → नया <b>Project</b> बनाएँ</>, <>Open Google Cloud → create a new <b>Project</b></>],
            [<><b>APIs &amp; Services → Library</b> में <b>YouTube Data API v3</b> ढूँढकर <b>Enable</b> करें</>, <>In <b>APIs &amp; Services → Library</b>, find <b>YouTube Data API v3</b> and <b>Enable</b> it</>],
            [<><b>OAuth consent screen</b>: External चुनें, अपना email <b>Test user</b> में डालें</>, <><b>OAuth consent screen</b>: choose External and add your email as a <b>Test user</b></>],
            [<><b>Credentials → Create credentials → OAuth client ID → Web application</b>, और <b>Authorized redirect URI</b> में यह link डालें:</>, <><b>Credentials → Create credentials → OAuth client ID → Web application</b>, and add this link as an <b>Authorized redirect URI</b>:</>],
            [<>मिला हुआ <b>Client ID</b> और <b>Client secret</b> नीचे डालें</>, <>Paste the <b>Client ID</b> and <b>Client secret</b> below</>],
          ]} />
          {setup?.redirect_urls.google && <Copy value={setup.redirect_urls.google} lang={lang} />}
          <OpenSite href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" lang={lang} />
          <KeyForm group="google" lang={lang} onDone={onNext} fields={[["google_client_id", "Client ID", false], ["google_client_secret", "Client secret", true]]} />
          <p className="mt-2 text-sm text-neutral-500">
            {t(lang, "ध्यान दें: Google की जाँच (audit) पूरी होने तक YouTube पर डाले गए वीडियो private रहते हैं।",
              "Note: until Google's API audit is done, uploaded YouTube videos stay private.")}
          </p>
        </>
      );
    case "connect":
      return <ConnectStep lang={lang} platform={platform} account={account} settings={settings} onDone={onNext} />;
    case "brief":
      return <QuickBrief lang={lang} platform={platform} account={account} onDone={onNext} />;
    case "goal":
      return <QuickGoal lang={lang} account={account} onDone={onNext} />;
    case "go":
      return <GoStep lang={lang} brief={brief} onStarted={() => onManual(true)} />;
  }
}

function Why({ lang, hi, en }: { lang: Lang; hi: string; en: string }) {
  return <p className="mb-3 rounded-lg bg-neutral-50 p-3 text-neutral-700">{t(lang, hi, en)}</p>;
}

function Steps({ lang, items }: { lang: Lang; items: [React.ReactNode, React.ReactNode][] }) {
  return (
    <ol className="mb-3 flex flex-col gap-2">
      {items.map(([hi, en], i) => (
        <li key={i} className="flex gap-3">
          <span aria-hidden className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-neutral-900 text-sm font-bold text-white">{i + 1}</span>
          <span>{lang === "hi" ? hi : en}</span>
        </li>
      ))}
    </ol>
  );
}

function OpenSite({ href, lang }: { href: string; lang: Lang }) {
  return (
    <a href={href} target="_blank" rel="noreferrer"
      className="mb-4 inline-flex items-center gap-2 rounded-lg border-2 border-neutral-900 px-4 py-2 font-medium">
      {t(lang, "वेबसाइट खोलें ↗", "Open the website ↗")}
    </a>
  );
}

function Copy({ value, lang }: { value: string; lang: Lang }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      <code className="min-w-0 break-all rounded bg-neutral-100 px-2 py-1 text-sm">{value}</code>
      <button type="button" className="rounded-lg bg-neutral-900 px-3 py-1.5 text-sm text-white" onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch {
          /* clipboard refused: the link is selectable text */
        }
      }}>
        {copied ? t(lang, "copy हो गया ✓", "Copied ✓") : t(lang, "copy करें", "Copy")}
      </button>
    </div>
  );
}

function DoneButton({ lang, onClick }: { lang: Lang; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="rounded-lg bg-neutral-900 px-5 py-2.5 font-medium text-white">
      {t(lang, "हाँ, यह हो गया", "Yes, done")}
    </button>
  );
}

function BigLink({ href, children, light }: { href: string; children: React.ReactNode; light?: boolean }) {
  return (
    <Link href={href} className={`rounded-lg px-4 py-2.5 font-medium ${light ? "border-2 border-neutral-900 bg-white" : "bg-neutral-900 text-white"}`}>
      {children}
    </Link>
  );
}

/** Saves the step's keys, then runs the service's connection test and says plainly whether it worked. */
function KeyForm({ group, fields, lang, onDone, extra }: {
  group: string; fields: [string, string, boolean][]; lang: Lang; onDone: () => void; extra?: Record<string, string>;
}) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const filled = Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim()));
  const run = useMutation({
    mutationFn: async () => {
      if (Object.keys(filled).length) await client.saveSettings({ ...extra, ...filled });
      return client.testSettings(group);
    },
    onSuccess: (r) => {
      setResult(r);
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["setup"] });
      if (r.ok) {
        setValues({});
        setTimeout(onDone, 900);
      }
    },
    onError: (e) => setResult({ ok: false, message: (e as Error).message }),
  });
  return (
    <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); run.mutate(); }}>
      {fields.map(([key, label, secret]) => (
        <label key={key} className="flex flex-col gap-1">
          <span className="font-medium">{label}</span>
          <input className="input text-base" type={secret ? "password" : "text"} autoComplete="off" spellCheck={false}
            value={values[key] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))}
            placeholder={t(lang, "यहाँ paste करें", "Paste here")} />
        </label>
      ))}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={run.isPending} className="rounded-lg bg-neutral-900 px-5 py-2.5 font-medium text-white disabled:opacity-50">
          {run.isPending ? t(lang, "जाँच रहे हैं…", "Checking…") : t(lang, "सेव करें और जाँचें", "Save and check")}
        </button>
        {result && (
          <span role="status" className={`font-medium ${result.ok ? "text-emerald-700" : "text-red-700"}`}>
            {result.ok ? t(lang, "✓ ठीक है! ", "✓ Works! ") : t(lang, "✕ नहीं चला: ", "✕ Didn't work: ")}
            <span className="font-normal">{result.message}</span>
          </span>
        )}
      </div>
    </form>
  );
}

function ConnectStep({ lang, platform, account, settings, onDone }: {
  lang: Lang; platform: Platform; account?: SocialAccount; settings?: SettingsGroup[]; onDone: () => void;
}) {
  const session = useStudioSession();
  const [error, setError] = useState<string | null>(null);
  if (account)
    return (
      <div className="flex flex-col gap-3">
        <p className="text-emerald-800">{t(lang, `✓ जुड़ गया: ${account.display_name}`, `✓ Connected: ${account.display_name}`)}</p>
        <DoneButton lang={lang} onClick={onDone} />
      </div>
    );
  const provider = platform === "youtube" ? "youtube" : "meta";
  const name = platform === "youtube" ? "YouTube" : "Facebook";
  return (
    <div className="flex flex-col gap-3">
      <Why lang={lang}
        hi={platform === "youtube" ? "बटन दबाएँ, Google की खिड़की खुलेगी। अपना YouTube channel चुनें और 'Allow' दबाएँ।"
          : platform === "instagram" ? "बटन दबाएँ, Facebook की खिड़की खुलेगी। अपना Page चुनें। जिस Page से Instagram जुड़ा है, वह साथ में जुड़ जाएगा।"
          : "बटन दबाएँ, Facebook की खिड़की खुलेगी। अपना Page चुनें और सारी अनुमतियाँ 'Allow' करें।"}
        en={platform === "youtube" ? "Press the button; Google opens. Pick your YouTube channel and press 'Allow'."
          : platform === "instagram" ? "Press the button; Facebook opens. Pick your Page; the Instagram account linked to it is connected too."
          : "Press the button; Facebook opens. Pick your Page and allow all permissions."} />
      <button type="button" className="self-start rounded-lg px-5 py-3 text-lg font-semibold text-white"
        style={{ background: platform === "youtube" ? "#c4302b" : "#1877f2" }}
        onClick={async () => {
          setError(null);
          try {
            const { url } = await api(session).connectUrl(provider);
            window.location.href = url;
          } catch (e) {
            setError((e as Error).message);
          }
        }}>
        {t(lang, `${name} से जोड़ें`, `Connect with ${name}`)}
      </button>
      {error && <p className="text-red-700">{error}</p>}
      {settings && <p className="text-sm text-neutral-500">{t(lang, "वापस आने पर यह कदम अपने-आप ✓ हो जाएगा।", "When you come back, this step ticks itself off.")}</p>}
    </div>
  );
}

const TONES: [string, string, string][] = [
  ["friendly", "दोस्ताना, आसान बातचीत जैसा", "Friendly and conversational"],
  ["informative", "जानकारी से भरा, भरोसेमंद", "Informative and trustworthy"],
  ["fun", "मज़ेदार और ऊर्जावान", "Fun and energetic"],
];

function QuickBrief({ lang, platform, account, onDone }: { lang: Lang; platform: Platform; account?: SocialAccount; onDone: () => void }) {
  const session = useStudioSession();
  const qc = useQueryClient();
  const [niche, setNiche] = useState("");
  const [tone, setTone] = useState("friendly");
  const [language, setLanguage] = useState(lang === "hi" ? "hi" : "en");
  const create = useMutation({
    mutationFn: () => {
      const [, toneHi, toneEn] = TONES.find(([k]) => k === tone)!;
      return api(session).createBrief({
        niche: niche.trim(), audience: `People interested in ${niche.trim()}`,
        tone: language === "hi" ? toneHi : toneEn, language, videos_per_run: platform === "facebook" ? 12 : 6,
        style_guide: "", banned_topics: [], formats: FORMATS_FOR[platform], account_ids: account ? [account.id] : [],
        auto_publish: false, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata",
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["briefs"] });
      onDone();
    },
  });
  if (!account) return <p>{t(lang, "पहले ऊपर वाले कदम में अपना account जोड़ें।", "First connect your account in the step above.")}</p>;
  return (
    <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (niche.trim().length >= 3) create.mutate(); }}>
      <label className="flex flex-col gap-1">
        <span className="font-medium">{t(lang, "आपका पेज किस बारे में है?", "What is your page about?")}</span>
        <input className="input text-base" value={niche} onChange={(e) => setNiche(e.target.value)}
          placeholder={t(lang, "जैसे: खाना बनाने के आसान तरीके", "e.g. Easy home cooking")} />
      </label>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 font-medium">{t(lang, "पोस्ट का अंदाज़", "Style")}</legend>
        <div className="flex flex-wrap gap-2">
          {TONES.map(([k, hi, en]) => (
            <button key={k} type="button" onClick={() => setTone(k)} aria-pressed={tone === k}
              className={`rounded-lg border-2 px-3 py-2 ${tone === k ? "border-neutral-900 bg-neutral-900 text-white" : "border-neutral-200"}`}>
              {t(lang, hi, en)}
            </button>
          ))}
        </div>
      </fieldset>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 font-medium">{t(lang, "पोस्ट की भाषा", "Language of the posts")}</legend>
        <div className="flex gap-2">
          {[["hi", "हिंदी"], ["en", "English"]].map(([k, label]) => (
            <button key={k} type="button" onClick={() => setLanguage(k)} aria-pressed={language === k}
              className={`rounded-lg border-2 px-3 py-2 ${language === k ? "border-neutral-900 bg-neutral-900 text-white" : "border-neutral-200"}`}>
              {label}
            </button>
          ))}
        </div>
      </fieldset>
      {create.error && <p className="text-red-700">{(create.error as Error).message}</p>}
      <button type="submit" disabled={niche.trim().length < 3 || create.isPending}
        className="self-start rounded-lg bg-neutral-900 px-5 py-2.5 font-medium text-white disabled:opacity-40">
        {create.isPending ? t(lang, "बना रहे हैं…", "Saving…") : t(lang, "आगे बढ़ें", "Continue")}
      </button>
    </form>
  );
}

function QuickGoal({ lang, account, onDone }: { lang: Lang; account?: SocialAccount; onDone: () => void }) {
  const session = useStudioSession();
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: (target: number) => {
      const d = new Date();
      const today = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      return api(session).createGoal({ social_account_id: account!.id, target, starts_on: today, days: 30,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC" });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["goals"] });
      onDone();
    },
  });
  if (!account) return <p>{t(lang, "पहले अपना account जोड़ें।", "Connect your account first.")}</p>;
  return (
    <div className="flex flex-col gap-3">
      <Why lang={lang} hi="Goal रखने से Analytics में रोज़ दिखेगा कि आप आगे हैं या पीछे, और हर दिन कितने views चाहिए।"
        en="With a goal, Analytics shows every day whether you're ahead or behind, and how many views each day needs." />
      <div className="flex flex-wrap gap-2">
        {[[1_000_000, "10 लाख views, 30 दिन", "1 million views, 30 days"], [100_000, "1 लाख views, 30 दिन", "100,000 views, 30 days"]].map(([n, hi, en]) => (
          <button key={n as number} type="button" disabled={create.isPending} onClick={() => create.mutate(n as number)}
            className="rounded-lg border-2 border-neutral-900 px-4 py-2.5 font-medium disabled:opacity-50">
            {t(lang, hi as string, en as string)}
          </button>
        ))}
        <button type="button" onClick={onDone} className="rounded-lg px-4 py-2.5 text-neutral-600 underline">
          {t(lang, "अभी नहीं", "Not now")}
        </button>
      </div>
      {create.error && <p className="text-red-700">{(create.error as Error).message}</p>}
    </div>
  );
}

function GoStep({ lang, brief, onStarted }: { lang: Lang; brief?: Brief; onStarted: () => void }) {
  const session = useStudioSession();
  const router = useRouter();
  const start = useMutation({
    mutationFn: () => api(session).startRun(brief!.id),
    onSuccess: () => {
      onStarted();
      router.push("/runs");
    },
  });
  if (!brief) return <p>{t(lang, "पहले बताइए कि आपका पेज किस बारे में है (ऊपर वाला कदम)।", "First say what your page is about (step above).")}</p>;
  return (
    <div className="flex flex-col gap-3">
      <Why lang={lang} hi="AI अब आपकी पहली पोस्टों की योजना बनाएगा, लिखेगा और तैयार करेगा। हर पोस्ट छपने से पहले आपको Approvals में दिखेगी।"
        en="The AI will now plan, write and make your first posts. You'll see every post in Approvals before it goes out." />
      <button type="button" disabled={start.isPending} onClick={() => start.mutate()}
        className="self-start rounded-lg bg-emerald-600 px-6 py-3 text-lg font-semibold text-white disabled:opacity-50">
        {start.isPending ? t(lang, "शुरू हो रहा है…", "Starting…") : t(lang, "▶ शुरू करें", "▶ Start")}
      </button>
      {start.error && <p className="text-red-700">{(start.error as Error).message}</p>}
    </div>
  );
}
