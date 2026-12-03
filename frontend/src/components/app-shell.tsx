"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";
import { LangToggle } from "@/components/lang-toggle";
import { ALL_LINKS, isActive, label, Nav } from "@/components/nav";
import { t, useLang } from "@/lib/i18n";

export function Monogram({ size = "md" }: { size?: "md" | "lg" }) {
  const box = size === "lg" ? "h-12 w-12 text-2xl rounded-xl" : "h-8 w-8 text-[17px] rounded-lg";
  return (
    <span aria-hidden className={`flex shrink-0 items-center justify-center bg-gradient-to-br from-gold-400 to-gold-600 font-display font-semibold text-ink shadow-lift ${box}`}>
      S
    </span>
  );
}

export function Brand({ light = true }: { light?: boolean }) {
  return (
    <Link href="/overview" className="flex items-center gap-2.5">
      <Monogram />
      <span className={`font-display text-[17px] font-semibold tracking-tight ${light ? "text-white" : "text-ink"}`}>
        Social Studio
      </span>
    </Link>
  );
}

/** Signature layout: a midnight-navy sidebar with every page on desktop, a drawer on phones. */
export function AppShell({ children, userSlot }: { children: React.ReactNode; userSlot: React.ReactNode }) {
  const path = usePathname();
  const [lang] = useLang();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);
  const current = ALL_LINKS.find((l) => isActive(path, l.href));

  return (
    <div className="min-h-screen lg:pl-64">
      <aside id="sidebar"
        className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col bg-ink bg-[radial-gradient(120%_55%_at_0%_0%,#6b1424_0%,transparent_62%),radial-gradient(90%_40%_at_100%_100%,rgba(191,149,80,0.16)_0%,transparent_60%)] px-3 py-5 text-white transition-transform duration-200 lg:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex items-center justify-between px-3 pb-7">
          <Brand />
          <button type="button" className="rounded-md p-1 text-white/70 hover:bg-white/10 lg:hidden" onClick={() => setOpen(false)}
            aria-label={t(lang, "menu बंद करें", "Close menu")}>
            <Icon name="close" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto pl-3">
          <div className="-ml-3"><Nav onNavigate={() => setOpen(false)} /></div>
        </div>
        <div className="mx-3 mt-4 border-t border-white/10 pt-4">
          <p className="text-[11px] leading-relaxed text-white/40">
            {t(lang, "AI एजेंट योजना बनाते, लिखते और पोस्ट करते हैं। हर पोस्ट आपकी मंज़ूरी से जाती है।",
              "AI agents plan, write and publish. Every post waits for your approval.")}
          </p>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-40 bg-ink/50 backdrop-blur-sm lg:hidden" onClick={() => setOpen(false)} aria-hidden />}

      <header className="sticky top-0 z-30 border-b border-[#ebe2d6] bg-paper/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3 sm:px-6 lg:px-8">
          <button type="button" className="-ml-1 rounded-md p-1.5 text-neutral-700 hover:bg-black/5 lg:hidden"
            onClick={() => setOpen(true)} aria-label={t(lang, "menu खोलें", "Open menu")} aria-expanded={open} aria-controls="sidebar">
            <Icon name="menu" />
          </button>
          <span className="lg:hidden"><Brand light={false} /></span>
          {current && (
            <span className="hidden items-center gap-2 text-sm text-neutral-500 lg:flex">
              <span className="font-medium text-ink">{label(lang, current)}</span>
              <span aria-hidden className="text-gold-500">/</span>
              <span>{t(lang, ...current.desc)}</span>
            </span>
          )}
          <div className="ml-auto flex items-center gap-2">
            <LangToggle />
            {userSlot}
          </div>
        </div>
      </header>
      <div className="mx-auto max-w-7xl">{children}</div>
    </div>
  );
}
