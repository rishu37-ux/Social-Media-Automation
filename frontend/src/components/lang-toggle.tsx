"use client";

import { useLang } from "@/lib/i18n";

export function LangToggle() {
  const [lang, setLang] = useLang();
  return (
    <div className="flex overflow-hidden rounded-md border text-xs" role="group" aria-label="Language / भाषा">
      {(["hi", "en"] as const).map((l) => (
        <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l}
          className={`px-2 py-1 ${lang === l ? "bg-neutral-900 text-white" : "bg-white text-neutral-700"}`}>
          {l === "hi" ? "हिंदी" : "EN"}
        </button>
      ))}
    </div>
  );
}
