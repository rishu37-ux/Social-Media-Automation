"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type AIProviderInfo, type SettingsGroup } from "@/lib/api";
import { type Lang, t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

type Result = { ok: boolean; message: string } | null;

function useSettings() {
  const session = useStudioSession();
  return useQuery({ queryKey: ["settings"], queryFn: api(session).settings });
}
const fieldOf = (groups: SettingsGroup[] | undefined, key: string) =>
  groups?.flatMap((g) => g.fields).find((f) => f.key === key);
/** Current value of a non-secret setting (its preview is the value). */
const valueOf = (groups: SettingsGroup[] | undefined, key: string) => fieldOf(groups, key)?.preview ?? null;
const isSet = (groups: SettingsGroup[] | undefined, key: string | null) => !key || fieldOf(groups, key)?.source !== "none";

/** Save some settings, then run the group's connection test. */
function useSaveAndTest(group: string, onOk?: () => void) {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [result, setResult] = useState<Result>(null);
  const run = useMutation({
    mutationFn: async (values: Record<string, string | null>) => {
      if (Object.keys(values).length) await client.saveSettings(values);
      return client.testSettings(group);
    },
    onSuccess: (r) => {
      setResult(r);
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["setup"] });
      qc.invalidateQueries({ queryKey: ["ai-models"] });
      if (r.ok && onOk) setTimeout(onOk, 900);
    },
    onError: (e) => setResult({ ok: false, message: (e as Error).message }),
  });
  return { run, result, setResult };
}

function ResultLine({ lang, result }: { lang: Lang; result: Result }) {
  if (!result) return null;
  return (
    <p role="status" className={`text-sm font-medium ${result.ok ? "text-emerald-700" : "text-red-700"}`}>
      {result.ok ? t(lang, "✓ ठीक है! ", "✓ Works! ") : t(lang, "✕ नहीं चला: ", "✕ Didn't work: ")}
      <span className="font-normal">{result.message}</span>
    </p>
  );
}

function Badge({ tone, children }: { tone: "free" | "paid" | "on" | "saved"; children: React.ReactNode }) {
  const cls = { free: "bg-emerald-100 text-emerald-800", paid: "bg-neutral-100 text-neutral-600",
    on: "bg-brand-500 text-white", saved: "bg-brand-50 text-brand-700" }[tone];
  return <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium ${cls}`}>{children}</span>;
}

// ---------------- Daily AI budget ----------------

/** Today's AI calls and an optional daily cap (Autopilot holds back at 80%, every AI call stops at 100%). */
export function AIBudget() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [lang] = useLang();
  const settings = useSettings();
  const usage = useQuery({ queryKey: ["ai-usage"], queryFn: client.aiUsage, refetchInterval: 60_000 });
  const saved = valueOf(settings.data, "ai_daily_call_limit") ?? "";
  const [value, setValue] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => client.saveSettings({ ai_daily_call_limit: (value ?? "").trim() || null }),
    onSuccess: () => { setValue(null); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["ai-usage"] }); },
  });
  const u = usage.data;
  const share = u?.limit ? Math.min(1, u.calls / u.limit) : 0;
  return (
    <div className="mt-5 rounded-xl border border-neutral-200 bg-white p-4">
      <p className="font-medium text-ink">{t(lang, "रोज़ की AI सीमा", "Daily AI limit")}</p>
      <p className="text-xs text-neutral-500">
        {t(lang, "ताकि मुफ़्त tier ख़त्म न हो या बिल न बढ़े। 80% पर Autopilot नई runs रोक देता है; 100% पर हर AI call रुकती है। आधी रात (UTC) को फिर शुरू।",
          "So a free tier doesn't run out or a bill doesn't run away. At 80% Autopilot stops starting runs; at 100% every AI call stops until midnight UTC.")}
      </p>
      {u && (
        <div className="mt-3">
          <p className="text-sm text-neutral-700">
            {t(lang, "आज", "Today")}: <b>{u.calls}</b>{u.limit ? ` / ${u.limit}` : ""} {t(lang, "calls", "calls")} · {u.tokens.toLocaleString()} tokens
          </p>
          {u.limit > 0 && (
            <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-neutral-100" role="progressbar" aria-valuenow={u.calls} aria-valuemax={u.limit}>
              <div className={`h-full ${share >= 1 ? "bg-brand-600" : share >= 0.8 ? "bg-gold-500" : "bg-emerald-500"}`} style={{ width: `${share * 100}%` }} />
            </div>
          )}
        </div>
      )}
      <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <label className="flex flex-col gap-1 text-sm">
          <span>{t(lang, "रोज़ ज़्यादा से ज़्यादा calls (खाली = कोई सीमा नहीं)", "Max calls a day (blank = no limit)")}</span>
          <input className="input w-48" inputMode="numeric" pattern="[0-9]*" value={value ?? saved}
            onChange={(e) => setValue(e.target.value)} placeholder={t(lang, "जैसे 300", "e.g. 300")} />
        </label>
        <button type="submit" className="btn-outline" disabled={value === null || save.isPending}>{t(lang, "सेव करें", "Save")}</button>
        {save.error && <span className="text-sm text-red-700">{(save.error as Error).message}</span>}
      </form>
    </div>
  );
}

// ---------------- AI model ----------------

const AI_BLURB: Record<string, [string, string]> = {
  anthropic: ["सबसे भरोसेमंद लिखावट और योजना", "Most reliable writing and planning"],
  openai: ["ChatGPT वाले models", "The models behind ChatGPT"],
  gemini: ["Google का AI, मुफ़्त tier के साथ", "Google's AI, with a free tier"],
  groq: ["बहुत तेज़, मुफ़्त tier", "Very fast, free tier"],
  openrouter: ["एक चाबी से सैकड़ों models", "Hundreds of models with one key"],
  deepseek: ["सस्ता और अच्छा", "Low cost, capable"],
  mistral: ["यूरोप का AI", "European AI models"],
  ollama: ["आपके अपने server पर, पूरी तरह मुफ़्त", "On your own server, fully free"],
  custom: ["कोई भी OpenAI-जैसा API (manual)", "Any OpenAI-compatible API (manual)"],
};

export function AIModelSettings({ compact = false, onDone }: { compact?: boolean; onDone?: () => void }) {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const settings = useSettings();
  const providers = useQuery({ queryKey: ["ai-providers"], queryFn: client.aiProviders, staleTime: Infinity });
  const active = valueOf(settings.data, "ai_provider") ?? "anthropic";
  const [selected, setSelected] = useState<string | null>(null);
  const sel = selected ?? active;
  const provider = providers.data?.find((p) => p.id === sel);

  if (!providers.data || !settings.data) return <p className="text-sm text-neutral-500">{t(lang, "लोड हो रहा है…", "Loading…")}</p>;
  const shown = compact ? providers.data.filter((p) => ["anthropic", "openai", "gemini", "groq", "openrouter", "ollama"].includes(p.id) || p.id === sel)
    : providers.data;
  return (
    <div className="flex flex-col gap-4">
      <div className={`grid gap-2 ${compact ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-1 sm:grid-cols-2 xl:grid-cols-3"}`} role="radiogroup"
        aria-label={t(lang, "AI provider", "AI provider")}>
        {shown.map((p) => {
          const on = p.id === sel;
          return (
            <button key={p.id} type="button" role="radio" aria-checked={on} onClick={() => setSelected(p.id)}
              className={`flex flex-col items-start gap-1 rounded-xl border-2 p-3 text-left transition ${on ? "border-brand-500 bg-brand-50/50 shadow-card" : "border-neutral-200 bg-white hover:border-neutral-300"}`}>
              <span className="flex w-full flex-wrap items-center gap-1.5">
                <span className="mr-auto font-medium text-ink">{p.name}</span>
                {p.id === active && <Badge tone="on">{t(lang, "चालू", "In use")}</Badge>}
                {p.free ? <Badge tone="free">{t(lang, "मुफ़्त विकल्प", "Free option")}</Badge> : null}
                {p.key_field && isSet(settings.data, p.key_field) && p.id !== active && <Badge tone="saved">{t(lang, "चाबी सेव", "Key saved")}</Badge>}
              </span>
              <span className="text-xs text-neutral-500">{t(lang, ...(AI_BLURB[p.id] ?? ["", ""]))}</span>
            </button>
          );
        })}
      </div>
      {provider && <ProviderForm key={provider.id} lang={lang} provider={provider} active={provider.id === active}
        settings={settings.data} onDone={onDone} />}
    </div>
  );
}

function ProviderForm({ lang, provider, active, settings, onDone }: {
  lang: Lang; provider: AIProviderInfo; active: boolean; settings: SettingsGroup[]; onDone?: () => void;
}) {
  const session = useStudioSession();
  const keySaved = isSet(settings, provider.key_field);
  const savedModel = active ? valueOf(settings, "ai_model") : null;
  const savedBase = valueOf(settings, "ai_base_url");
  const [key, setKey] = useState("");
  const [model, setModel] = useState(savedModel ?? "");
  const [base, setBase] = useState(provider.needs_base_url ? (savedBase ?? (provider.id === "ollama" ? "http://localhost:11434/v1" : "")) : "");
  const models = useQuery({
    queryKey: ["ai-models", provider.id],
    queryFn: () => api(session).aiModels(provider.id),
    enabled: keySaved && (!provider.needs_base_url || !!savedBase || provider.id === "ollama"),
    staleTime: 60_000,
  });
  const { run, result } = useSaveAndTest("ai", onDone);
  useEffect(() => setModel(savedModel ?? ""), [savedModel]);

  const submit = () => {
    const values: Record<string, string | null> = { ai_provider: provider.id, ai_model: model.trim() || null };
    if (key.trim() && provider.key_field) values[provider.key_field] = key.trim();
    if (provider.needs_base_url) values.ai_base_url = base.trim() || null;
    run.mutate(values);
    setKey("");
  };
  const list = models.data?.models ?? [];
  return (
    <form className="card flex flex-col gap-4 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-ink">{provider.name}</h3>
        {provider.free && <span className="text-xs text-emerald-700">{provider.free}</span>}
        {provider.keys_url && (
          <a href={provider.keys_url} target="_blank" rel="noreferrer" className="ml-auto text-sm font-medium text-brand-600 hover:underline">
            {provider.key_field ? t(lang, "चाबी यहाँ से लें ↗", "Get a key ↗") : t(lang, "Download ↗", "Download ↗")}
          </a>
        )}
      </div>
      {provider.id === "ollama" && (
        <p className="rounded-lg bg-neutral-50 p-3 text-sm text-neutral-700">
          {t(lang, "Ollama install करें, फिर model download करें (जैसे ", "Install Ollama, then pull a model (e.g. ")}
          <code>ollama pull llama3.1</code>
          {t(lang, ")। Server का पता नीचे डालें। अगर Ollama दूसरे computer पर है, तो उसका पता डालें।",
            "). Enter its address below; use the other machine's address if Ollama runs elsewhere.")}
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {provider.key_field && (
          <label className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">{t(lang, "API चाबी", "API key")}</span>
            <input className="input" type="password" autoComplete="off" spellCheck={false} value={key}
              onChange={(e) => setKey(e.target.value)}
              placeholder={keySaved ? t(lang, `सेव है: ${fieldOf(settings, provider.key_field)?.preview ?? ""} (बदलने के लिए नई डालें)`,
                `Saved: ${fieldOf(settings, provider.key_field)?.preview ?? ""} (paste a new one to replace)`) : t(lang, "यहाँ paste करें", "Paste here")} />
          </label>
        )}
        {provider.needs_base_url && (
          <label className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">{t(lang, "Server का पता (Base URL)", "Server address (base URL)")}</span>
            <input className="input" value={base} onChange={(e) => setBase(e.target.value)} spellCheck={false}
              placeholder="https://api.example.com/v1" />
          </label>
        )}
        <label className="flex flex-col gap-1.5">
          <span className="text-sm font-medium">{t(lang, "Model", "Model")}</span>
          <input className="input" list={`models-${provider.id}`} value={model} onChange={(e) => setModel(e.target.value)}
            spellCheck={false} placeholder={provider.default_model ? t(lang, `खाली छोड़ें: ${provider.default_model}`, `Blank: ${provider.default_model}`)
              : t(lang, "model का नाम लिखें", "Type the model name")} />
          <datalist id={`models-${provider.id}`}>{list.map((m) => <option key={m} value={m} />)}</datalist>
          <span className="text-xs text-neutral-500">
            {list.length ? t(lang, `${list.length} models मिले: सूची से चुनें या खुद लिखें`, `${list.length} models found: pick from the list or type your own`)
              : models.data?.message ?? (keySaved ? t(lang, "model की सूची लोड हो रही है…", "Loading the model list…")
                : t(lang, "चाबी सेव करने पर models की सूची दिखेगी। आप नाम खुद भी लिख सकते हैं।", "Save the key to see the model list. You can also type a name."))}
          </span>
        </label>
      </div>
      {list.length > 0 && (
        <div className="flex flex-wrap gap-1.5" role="group" aria-label={t(lang, "सुझाए गए models", "Suggested models")}>
          {list.slice(0, 8).map((m) => (
            <button key={m} type="button" onClick={() => setModel(m)}
              className={`rounded-full border px-2.5 py-1 text-xs ${model === m ? "border-brand-500 bg-brand-50 text-brand-700" : "border-neutral-200 text-neutral-700 hover:border-neutral-300"}`}>
              {m}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={run.isPending} className="btn-primary">
          {run.isPending ? t(lang, "जाँच रहे हैं…", "Checking…") : active ? t(lang, "सेव करें और जाँचें", "Save and check")
            : t(lang, "इसे चालू करें और जाँचें", "Use this and check")}
        </button>
        <ResultLine lang={lang} result={result} />
      </div>
    </form>
  );
}

// ---------------- Voice ----------------

const VOICES: { id: string; hi: string; en: string; descHi: string; descEn: string; free: boolean; suggestions: [string, string][] }[] = [
  { id: "auto", hi: "अपने-आप", en: "Automatic", free: true, suggestions: [],
    descHi: "ElevenLabs की चाबी हो तो वह, नहीं तो मुफ़्त Edge आवाज़", descEn: "ElevenLabs if its key is saved, else the free Edge voice" },
  { id: "edge", hi: "Edge आवाज़ें", en: "Edge voices", free: true,
    descHi: "मुफ़्त, बिना चाबी, हिंदी समेत 70+ भाषाएँ", descEn: "Free, no key, 70+ languages including Hindi",
    suggestions: [["hi-IN-SwaraNeural", "हिंदी, महिला / Hindi, female"], ["hi-IN-MadhurNeural", "हिंदी, पुरुष / Hindi, male"],
      ["en-IN-NeerjaNeural", "Indian English, female"], ["en-IN-PrabhatNeural", "Indian English, male"],
      ["en-US-AriaNeural", "US English, female"], ["en-US-GuyNeural", "US English, male"]] },
  { id: "piper", hi: "Piper (offline)", en: "Piper (offline)", free: true,
    descHi: "मुफ़्त, आपके server पर चलता है, internet नहीं चाहिए", descEn: "Free, runs on your server, no internet needed",
    suggestions: [["hi_IN-pratham-medium", "हिंदी / Hindi"], ["en_US-lessac-medium", "English"]] },
  { id: "elevenlabs", hi: "ElevenLabs", en: "ElevenLabs", free: false,
    descHi: "सबसे असली जैसी आवाज़ (paid)", descEn: "Most natural voices (paid)", suggestions: [] },
  { id: "openai", hi: "OpenAI आवाज़ें", en: "OpenAI voices", free: false,
    descHi: "OpenAI की चाबी से (paid)", descEn: "Uses your OpenAI key (paid)",
    suggestions: [["alloy", "alloy"], ["coral", "coral"], ["sage", "sage"], ["verse", "verse"]] },
];

export function VoiceSettings({ onDone }: { onDone?: () => void }) {
  const [lang] = useLang();
  const settings = useSettings();
  const active = valueOf(settings.data, "voice_provider") ?? "auto";
  const [selected, setSelected] = useState<string | null>(null);
  const sel = selected ?? active;
  const voice = VOICES.find((v) => v.id === sel)!;
  const [name, setName] = useState("");
  const [elKey, setElKey] = useState("");
  const [elVoice, setElVoice] = useState("");
  const { run, result } = useSaveAndTest("voice", onDone);
  useEffect(() => setName(valueOf(settings.data, "voice_name") ?? ""), [settings.data]);
  if (!settings.data) return <p className="text-sm text-neutral-500">{t(lang, "लोड हो रहा है…", "Loading…")}</p>;

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-5" role="radiogroup" aria-label={t(lang, "आवाज़", "Voice")}>
        {VOICES.map((v) => {
          const on = v.id === sel;
          return (
            <button key={v.id} type="button" role="radio" aria-checked={on} onClick={() => setSelected(v.id)}
              className={`flex flex-col items-start gap-1 rounded-xl border-2 p-3 text-left transition ${on ? "border-brand-500 bg-brand-50/50 shadow-card" : "border-neutral-200 bg-white hover:border-neutral-300"}`}>
              <span className="flex w-full flex-wrap items-center gap-1.5">
                <span className="mr-auto font-medium text-ink">{t(lang, v.hi, v.en)}</span>
                {v.id === active && <Badge tone="on">{t(lang, "चालू", "In use")}</Badge>}
              </span>
              <Badge tone={v.free ? "free" : "paid"}>{v.free ? t(lang, "मुफ़्त", "Free") : t(lang, "Paid", "Paid")}</Badge>
              <span className="text-xs text-neutral-500">{t(lang, v.descHi, v.descEn)}</span>
            </button>
          );
        })}
      </div>
      <form className="card flex flex-col gap-4 p-4 sm:p-5" onSubmit={(e) => {
        e.preventDefault();
        const values: Record<string, string | null> = { voice_provider: sel === "auto" ? null : sel,
          voice_name: sel === "auto" || sel === "elevenlabs" ? null : (name.trim() || null) };
        if (elKey.trim()) values.elevenlabs_api_key = elKey.trim();
        if (elVoice.trim()) values.elevenlabs_default_voice_id = elVoice.trim();
        run.mutate(values);
        setElKey("");
      }}>
        {sel === "edge" && (
          <p className="rounded-lg bg-amber-50 p-3 text-xs text-amber-900">
            {t(lang, "Edge आवाज़ें Microsoft Edge की 'पढ़कर सुनाओ' सेवा से आती हैं। यह मुफ़्त है पर official API नहीं है; बंद हो जाए तो Piper या ElevenLabs चुनें।",
              "Edge voices come from Microsoft Edge's read-aloud service. It's free but not an official API; if it stops working, choose Piper or ElevenLabs.")}
          </p>
        )}
        {voice.suggestions.length > 0 && (
          <label className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">{t(lang, "आवाज़ का नाम", "Voice name")}</span>
            <input className="input" list={`voices-${sel}`} value={name} onChange={(e) => setName(e.target.value)} spellCheck={false}
              placeholder={t(lang, "खाली छोड़ें: पोस्ट की भाषा के हिसाब से अपने-आप", "Blank: chosen by the post's language")} />
            <datalist id={`voices-${sel}`}>{voice.suggestions.map(([v, d]) => <option key={v} value={v}>{d}</option>)}</datalist>
            <span className="flex flex-wrap gap-1.5 pt-1">
              {voice.suggestions.map(([v, d]) => (
                <button key={v} type="button" onClick={() => setName(v)} title={d}
                  className={`rounded-full border px-2.5 py-1 text-xs ${name === v ? "border-brand-500 bg-brand-50 text-brand-700" : "border-neutral-200 text-neutral-700 hover:border-neutral-300"}`}>
                  {d.split(" / ")[lang === "hi" ? 0 : 1] ?? d}
                </button>
              ))}
            </span>
          </label>
        )}
        {(sel === "elevenlabs" || sel === "auto") && (
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <span className="text-sm font-medium">{t(lang, "ElevenLabs चाबी", "ElevenLabs key")} {sel === "auto" && <span className="font-normal text-neutral-500">({t(lang, "वैकल्पिक", "optional")})</span>}</span>
              <input className="input" type="password" autoComplete="off" value={elKey} onChange={(e) => setElKey(e.target.value)}
                placeholder={isSet(settings.data, "elevenlabs_api_key") ? `${t(lang, "सेव है", "Saved")}: ${fieldOf(settings.data, "elevenlabs_api_key")?.preview}` : "sk_…"} />
            </label>
            <label className="flex flex-col gap-1.5">
              <span className="text-sm font-medium">{t(lang, "ElevenLabs voice ID", "ElevenLabs voice ID")}</span>
              <input className="input" value={elVoice} onChange={(e) => setElVoice(e.target.value)} spellCheck={false}
                placeholder={valueOf(settings.data, "elevenlabs_default_voice_id") ?? "21m00Tcm4TlvDq8ikWAM"} />
            </label>
          </div>
        )}
        {sel === "openai" && !isSet(settings.data, "openai_api_key") && (
          <p className="text-sm text-amber-800">{t(lang, "पहले ऊपर AI model में OpenAI की चाबी सेव करें।", "Save an OpenAI key under AI model above first.")}</p>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" disabled={run.isPending} className="btn-primary">
            {run.isPending ? t(lang, "जाँच रहे हैं…", "Checking…") : t(lang, "सेव करें और जाँचें", "Save and check")}
          </button>
          <ResultLine lang={lang} result={result} />
        </div>
      </form>
    </div>
  );
}

// ---------------- Visuals ----------------

const STOCK: { group: string; key: string; name: string; url: string; hi: string; en: string }[] = [
  { group: "pexels", key: "pexels_api_key", name: "Pexels", url: "https://www.pexels.com/api/",
    hi: "मुफ़्त फ़ोटो और वीडियो, commercial use की अनुमति", en: "Free photos and videos, commercial use allowed" },
  { group: "pixabay", key: "pixabay_api_key", name: "Pixabay", url: "https://pixabay.com/api/docs/",
    hi: "मुफ़्त फ़ोटो और वीडियो, दूसरा स्रोत (Pexels में न मिले तो)", en: "Free photos and videos, a second source when Pexels has nothing" },
];

export function VisualSettings() {
  const [lang] = useLang();
  const settings = useSettings();
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {STOCK.map((s) => <StockCard key={s.group} lang={lang} stock={s} settings={settings.data} />)}
      <div className="card p-4 sm:p-5 md:col-span-2">
        <h3 className="font-semibold text-ink">{t(lang, "वीडियो कैसे बनता है", "How videos are made")}</h3>
        <ol className="mt-2 grid gap-2 text-sm text-neutral-700 sm:grid-cols-4">
          {[[t(lang, "AI script लिखता है", "AI writes the script"), t(lang, "आपके चुने model से", "With the model you chose")],
            [t(lang, "आवाज़ बनती है", "Voiceover"), t(lang, "मुफ़्त Edge/Piper या ElevenLabs", "Free Edge/Piper or ElevenLabs")],
            [t(lang, "हर scene के clips", "Clips for each scene"), t(lang, "Pexels और Pixabay से मुफ़्त", "Free from Pexels and Pixabay")],
            [t(lang, "वीडियो जुड़ता है", "Video is assembled"), t(lang, "आपके server पर ffmpeg से, मुफ़्त", "On your server with ffmpeg, free")]]
            .map(([a, b], i) => (
              <li key={i} className="rounded-xl bg-neutral-50 p-3">
                <span className="text-xs font-semibold text-brand-600">{i + 1}</span>
                <p className="font-medium text-ink">{a}</p>
                <p className="text-xs text-neutral-500">{b}</p>
              </li>
            ))}
        </ol>
        <p className="mt-3 text-xs text-neutral-500">
          {t(lang, "AI से पूरा वीडियो बनाने वाली सेवाएँ (Veo, Runway, Kling, Luma) अभी मुफ़्त नहीं हैं। उनके लिए जोड़ने की जगह code में तैयार है; ज़रूरत हो तो बताइए।",
            "AI text-to-video services (Veo, Runway, Kling, Luma) aren't free. The code has a ready slot to plug one in when you want it.")}
        </p>
      </div>
    </div>
  );
}

function StockCard({ lang, stock, settings }: { lang: Lang; stock: (typeof STOCK)[number]; settings?: SettingsGroup[] }) {
  const [key, setKey] = useState("");
  const { run, result } = useSaveAndTest(stock.group);
  const saved = settings && isSet(settings, stock.key);
  return (
    <form className="card flex flex-col gap-3 p-4 sm:p-5" onSubmit={(e) => { e.preventDefault(); run.mutate(key.trim() ? { [stock.key]: key.trim() } : {}); setKey(""); }}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-ink">{stock.name}</h3>
        <Badge tone="free">{t(lang, "मुफ़्त", "Free")}</Badge>
        {saved && <Badge tone="saved">{t(lang, "चाबी सेव", "Key saved")}</Badge>}
        <a href={stock.url} target="_blank" rel="noreferrer" className="ml-auto text-sm font-medium text-brand-600 hover:underline">
          {t(lang, "मुफ़्त चाबी लें ↗", "Get a free key ↗")}
        </a>
      </div>
      <p className="text-sm text-neutral-600">{t(lang, stock.hi, stock.en)}</p>
      <input className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)}
        aria-label={`${stock.name} API key`}
        placeholder={saved ? `${t(lang, "सेव है", "Saved")}: ${fieldOf(settings, stock.key)?.preview}` : t(lang, "API चाबी यहाँ paste करें", "Paste the API key")} />
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={run.isPending} className="btn-primary">
          {run.isPending ? t(lang, "जाँच रहे हैं…", "Checking…") : t(lang, "सेव करें और जाँचें", "Save and check")}
        </button>
        <ResultLine lang={lang} result={result} />
      </div>
    </form>
  );
}
