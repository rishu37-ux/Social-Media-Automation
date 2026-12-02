"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";
import { LangToggle } from "@/components/lang-toggle";
import { ALL_LINKS, isActive, label, Nav } from "@/components/nav";
import { t, useLang } from "@/lib/i18n";

function Brand() {
  return (
    <Link href="/overview" className="flex items-center gap-2.5">
      <span aria-hidden className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-brand-500 to-violet-500 text-sm font-bold text-white shadow-lift">
        S
      </span>
      <span className="text-[15px] font-semibold tracking-tight">
        Social <span className="font-normal opacity-70">Studio</span>
      </span>
    </Link>
  );
}

/** Signature layout: a navy sidebar with every page on desktop, a drawer on phones. */
export function AppShell({ children, userSlot }: { children: React.ReactNode; userSlot: React.ReactNode }) {
  const path = usePathname();
  const [lang] = useLang();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);
  const current = ALL_LINKS.find((l) => isActive(path, l.href));

  return (
    <div className="min-h-screen lg:pl-64">
      <aside id="sidebar"
        className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col bg-ink px-3 py-5 text-white transition-transform duration-200 lg:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex items-center justify-between px-3 pb-6">
          <Brand />
          <button type="button" className="rounded-md p-1 text-white/70 hover:bg-white/10 lg:hidden" onClick={() => setOpen(false)}
            aria-label={t(lang, "menu बंद करें", "Close menu")}>
            <Icon name="close" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto pl-3 pr-0">
          <div className="-ml-3"><Nav onNavigate={() => setOpen(false)} /></div>
        </div>
        <p className="px-3 pt-4 text-[11px] leading-relaxed text-white/35">
          {t(lang, "AI एजेंट योजना बनाते, लिखते और पोस्ट करते हैं। हर पोस्ट आपकी मंज़ूरी से जाती है।",
            "AI agents plan, write and post. Every post waits for your approval.")}
        </p>
      </aside>
      {open && <div className="fixed inset-0 z-40 bg-ink/40 backdrop-blur-sm lg:hidden" onClick={() => setOpen(false)} aria-hidden />}

      <header className="sticky top-0 z-30 border-b border-neutral-200/70 bg-white/80 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3 sm:px-6 lg:px-8">
          <button type="button" className="-ml-1 rounded-md p-1.5 text-neutral-700 hover:bg-neutral-100 lg:hidden"
            onClick={() => setOpen(true)} aria-label={t(lang, "menu खोलें", "Open menu")} aria-expanded={open} aria-controls="sidebar">
            <Icon name="menu" />
          </button>
          <span className="text-ink lg:hidden"><Brand /></span>
          {current && (
            <span className="hidden items-center gap-2 text-sm text-neutral-500 lg:flex">
              <Icon name={current.icon} className="h-4 w-4" />
              <span className="font-medium text-neutral-900">{label(lang, current)}</span>
              <span aria-hidden>·</span>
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
