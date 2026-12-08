"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Icon } from "@/components/icons";
import { api, type HealthCheck } from "@/lib/api";
import { t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

const DOT: Record<HealthCheck["status"], string> = { ok: "bg-emerald-500", warn: "bg-gold-400", error: "bg-brand-600" };
const WORD: Record<HealthCheck["status"], [string, string]> = {
  ok: ["सब ठीक है", "All good"], warn: ["ध्यान दें", "Needs a look"], error: ["कुछ बंद है", "Something is down"] };

export default function HealthPage() {
  const session = useStudioSession();
  const client = api(session);
  const [lang] = useLang();
  const health = useQuery({ queryKey: ["health", session.workspaceId], queryFn: client.health, refetchInterval: 30_000 });
  const setup = useQuery({ queryKey: ["setup", session.workspaceId], queryFn: client.setup });
  const status = health.data?.status;

  return (
    <main className="page">
      <div>
        <p className="eyebrow">{t(lang, "सेटअप", "Setup")}</p>
        <h1 className="title mt-1">{t(lang, "सिस्टम की सेहत", "System health")}</h1>
        <p className="mt-1 max-w-3xl text-sm text-neutral-600">
          {t(lang, "क्या database, workers, scheduler, AI और accounts ठीक चल रहे हैं। हर 30 सेकंड में अपने आप ताज़ा होता है।",
            "Whether the database, workers, scheduler, AI and accounts are running. Refreshes every 30 seconds.")}
        </p>
      </div>

      {health.isLoading && <p className="text-sm text-neutral-500">Checking…</p>}
      {health.isError && <p className="card p-5 text-sm text-brand-700">{t(lang, "Server से जवाब नहीं आया। ", "The server didn't answer. ")}{(health.error as Error).message}</p>}
      {status && (
        <section className="card flex items-center gap-4 p-5" aria-live="polite">
          <span className={`h-4 w-4 shrink-0 rounded-full ${DOT[status]}`} aria-hidden />
          <div className="flex-1">
            <p className="font-display text-xl text-ink">{t(lang, ...WORD[status])}</p>
            <p className="text-xs text-neutral-500">
              {t(lang, "आख़िरी जाँच", "Last checked")} {new Date(health.data?.checked_at ?? Date.now()).toLocaleTimeString()}
            </p>
          </div>
          <button type="button" className="btn-outline" onClick={() => health.refetch()} disabled={health.isFetching}>
            {health.isFetching ? "…" : t(lang, "फिर जाँचें", "Check again")}
          </button>
        </section>
      )}

      {health.data && (
        <ul className="card divide-y divide-[#efe7dc]">
          {health.data.checks.map((c) => (
            <li key={c.id} className="flex items-start gap-3 px-5 py-3">
              <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${DOT[c.status]}`} aria-label={c.status} />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-ink">{c.label}</p>
                <p className="break-words text-sm text-neutral-600">{c.detail}</p>
                {c.fix && <p className="mt-0.5 text-xs text-brand-700">→ {c.fix}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}

      {setup.data?.is_admin ? <TelegramCard /> : (
        <p className="text-sm text-neutral-500">{t(lang, "फ़ोन alerts सिर्फ़ admin सेट कर सकता है।", "Only an admin can set up phone alerts.")}</p>
      )}
    </main>
  );
}

function TelegramCard() {
  const session = useStudioSession();
  const client = api(session);
  const qc = useQueryClient();
  const [lang] = useLang();
  const settings = useQuery({ queryKey: ["settings"], queryFn: client.settings });
  const group = settings.data?.find((g) => g.group === "alerts");
  const field = (key: string) => group?.fields.find((f) => f.key === key);
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const save = useMutation({
    mutationFn: async () => {
      const changed = Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim() !== ""));
      if (Object.keys(changed).length) await client.saveSettings(changed);
      return client.testSettings("alerts");
    },
    onSuccess: (r) => { setResult(r); setValues({}); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["health"] }); },
    onError: (e) => setResult({ ok: false, message: (e as Error).message }),
  });

  const input = (key: string, label: string, type = "text") => {
    const f = field(key);
    return (
      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink">{label}</span>
        <input className="input" type={type} autoComplete="off" value={values[key] ?? ""}
          placeholder={f && f.source !== "none" ? (f.preview ?? t(lang, "सेव है", "Saved")) : f?.placeholder ?? ""}
          onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))} />
      </label>
    );
  };

  return (
    <section className="card p-5" aria-labelledby="tg">
      <div className="flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-ink text-gold-400"><Icon name="send" className="h-4 w-4" /></span>
        <div>
          <h2 id="tg" className="font-semibold text-ink">{t(lang, "फ़ोन पर alerts (Telegram, मुफ़्त)", "Alerts on your phone (Telegram, free)")}</h2>
          <p className="text-xs text-neutral-500">
            {t(lang, "पोस्ट fail होने, clips तैयार होने, autopilot रुकने/चालू होने और account reconnect की ज़रूरत पर तुरंत message; साथ में रोज़ का छोटा summary।",
              "Instant messages when a post fails, clips are ready, autopilot pauses or unlocks, or an account needs reconnecting; plus a short daily summary.")}
          </p>
        </div>
      </div>
      <ol className="mt-4 list-decimal space-y-1 pl-5 text-sm text-neutral-700">
        <li>{t(lang, "Telegram में @BotFather खोलें, /newbot भेजें, नाम दें। वो एक token देगा: उसे नीचे डालें।",
          "In Telegram, open @BotFather, send /newbot and pick a name. Paste the token it gives you below.")}</li>
        <li>{t(lang, "अपने नए bot को खोलकर Start दबाएँ (वरना वो आपको message नहीं भेज सकता)।",
          "Open your new bot and press Start (otherwise it can't message you).")}</li>
        <li>{t(lang, "@userinfobot को कुछ भी भेजें: वो आपका chat id (एक number) बताएगा।",
          "Send anything to @userinfobot: it replies with your chat id (a number).")}</li>
      </ol>
      <form className="mt-4 grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        {input("telegram_bot_token", "Bot token", "password")}
        {input("telegram_chat_id", t(lang, "आपका chat id", "Your chat id"))}
        {input("alert_digest_time", t(lang, "रोज़ का summary (HH:MM, खाली = बंद)", "Daily summary at (HH:MM, blank = off)"))}
        {input("alert_timezone", t(lang, "Time zone", "Time zone"))}
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <button type="submit" className="btn-primary" disabled={save.isPending}>
            {save.isPending ? "…" : t(lang, "सेव करें और test message भेजें", "Save and send a test message")}
          </button>
          {result && (
            <p role="status" className={`text-sm ${result.ok ? "text-emerald-700" : "text-brand-700"}`}>{result.message}</p>
          )}
        </div>
      </form>
    </section>
  );
}
