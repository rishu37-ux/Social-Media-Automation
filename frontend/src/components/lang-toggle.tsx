"use client";

import { useLang } from "@/lib/i18n";

/** English by default; Hindi is optional. */
export function LangToggle() {
  const [lang, setLang] = useLang();
  return (
    <div className="flex rounded-lg border border-[#e8ddd0] bg-white p-0.5 text-xs" role="group" aria-label="Language">
      {(["en", "hi"] as const).map((l) => (
        <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l}
          className={`rounded-md px-2.5 py-1 font-medium transition ${lang === l ? "bg-ink text-white" : "text-neutral-500 hover:text-neutral-800"}`}>
          {l === "hi" ? "हिंदी" : "EN"}
        </button>
      ))}
    </div>
  );
}
