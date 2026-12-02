"use client";

import { useEffect, useState } from "react";

/** Interface language for the Start guide and activity logs. Remembered per browser. */
export type Lang = "hi" | "en";
const KEY = "studio:lang";
const EVENT = "studio:lang-change";

function read(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "hi" || saved === "en") return saved;
  } catch {
    /* storage unavailable */
  }
  return typeof navigator !== "undefined" && navigator.language?.toLowerCase().startsWith("en-us") ? "en" : "hi";
}

export function useLang(): [Lang, (l: Lang) => void] {
  const [lang, setLang] = useState<Lang>("hi");
  useEffect(() => {
    setLang(read());
    const on = () => setLang(read());
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  const change = (l: Lang) => {
    try {
      localStorage.setItem(KEY, l);
    } catch {
      /* not remembered */
    }
    setLang(l);
    window.dispatchEvent(new Event(EVENT));
  };
  return [lang, change];
}

/** Pick the text for the current language: t(lang, "हिंदी", "English"). */
export const t = (lang: Lang, hi: string, en: string) => (lang === "hi" ? hi : en);
