"use client";

import { useLang } from "@/lib/i18n";

export function LangToggle() {
  const [lang, setLang] = useLang();
  return (
    <div className="flex rounded-lg border border-neutral-200 bg-neutral-100 p-0.5 text-xs" role="group" aria-label="Language / भाषा">
      {(["hi", "en"] as const).map((l) => (
        <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l}
          className={`rounded-md px-2.5 py-1 font-medium transition ${lang === l ? "bg-white text-ink shadow-card" : "text-neutral-500 hover:text-neutral-800"}`}>
          {l === "hi" ? "हिंदी" : "EN"}
        </button>
      ))}
    </div>
  );
}
