"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Icon, type IconName } from "@/components/icons";
import { type Lang, t, useLang } from "@/lib/i18n";

export interface NavLink { href: string; icon: IconName; hi: string; en: string; desc: [string, string] }

/** Every page of the portal, grouped. Also drives the Dashboard's "everything in one place" grid. */
export const NAV_GROUPS: { hi: string; en: string; links: NavLink[] }[] = [
  { hi: "देखें", en: "Insights", links: [
    { href: "/overview", icon: "home", hi: "डैशबोर्ड", en: "Dashboard", desc: ["सब कुछ एक नज़र में", "Everything at a glance"] },
    { href: "/analytics", icon: "chart", hi: "Analytics और लक्ष्य", en: "Analytics & goals", desc: ["रोज़ के views और goal", "Daily views and goals"] },
    { href: "/calendar", icon: "calendar", hi: "कैलेंडर", en: "Content calendar", desc: ["कौन सी पोस्ट कब जाएगी", "What goes out when"] },
    { href: "/timing", icon: "clock", hi: "सबसे अच्छा समय", en: "Best times & trends", desc: ["कब और क्या post करें", "When to post and what works"] },
    { href: "/funnels", icon: "funnel", hi: "फ़नल", en: "Funnels", desc: ["हर प्लेटफ़ॉर्म का फ़नल", "Each platform's funnel"] },
  ] },
  { hi: "बनाएँ", en: "Create", links: [
    { href: "/runs", icon: "play", hi: "एजेंट का काम", en: "Agent runs", desc: ["पोस्टें बनती हुई देखें", "Watch posts being made"] },
    { href: "/approvals", icon: "check", hi: "मंज़ूरी", en: "Approvals", desc: ["पोस्ट approve करें", "Approve posts"] },
    { href: "/clipper", icon: "film", hi: "Clipper", en: "Clipper", desc: ["लंबे वीडियो से reels", "Reels from your long videos"] },
    { href: "/briefs", icon: "doc", hi: "Briefs", en: "Briefs", desc: ["पेज किस बारे में है", "What each page is about"] },
  ] },
  { hi: "ऑटोमेशन", en: "Automation", links: [
    { href: "/agents", icon: "bot", hi: "एजेंट और workflow", en: "Agents & workflow", desc: ["कौन सा एजेंट क्या कर रहा है", "Who does what, live"] },
    { href: "/share", icon: "share", hi: "Share kit", en: "Share kit", desc: ["Groups में share करने के लिए तैयार", "Ready-to-share for groups"] },
  ] },
  { hi: "सेटअप", en: "Setup", links: [
    { href: "/start", icon: "rocket", hi: "शुरू करें", en: "Get started", desc: ["आसान, कदम-दर-कदम", "Step-by-step guide"] },
    { href: "/ai", icon: "spark", hi: "AI, आवाज़ और वीडियो", en: "AI, voice & video", desc: ["कोई भी AI model, मुफ़्त आवाज़ें", "Any AI model, free voices"] },
    { href: "/accounts", icon: "link", hi: "Accounts", en: "Accounts", desc: ["Facebook, Instagram, YouTube", "Facebook, Instagram, YouTube"] },
    { href: "/music", icon: "music", hi: "म्यूज़िक", en: "Music", desc: ["लाइसेंस वाले tracks", "Licensed tracks"] },
    { href: "/health", icon: "pulse", hi: "सिस्टम की सेहत", en: "System health", desc: ["सब चल रहा है? फ़ोन पर alerts", "Is everything running? Phone alerts"] },
    { href: "/setup", icon: "gear", hi: "सारी सेटिंग", en: "All settings", desc: ["हर चाबी एक जगह", "Every key in one place"] },
    { href: "/team", icon: "users", hi: "टीम और account", en: "Team & account", desc: ["लोग जोड़ें, password बदलें", "Add people, change password"] },
  ] },
];
export const ALL_LINKS = NAV_GROUPS.flatMap((g) => g.links);

export const isActive = (path: string, href: string) => path === href || path.startsWith(`${href}/`);
export const label = (lang: Lang, l: NavLink) => t(lang, l.hi, l.en);

export function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname();
  const [lang] = useLang();
  return (
    <nav className="flex flex-col gap-6" aria-label={t(lang, "मुख्य menu", "Main")}>
      {NAV_GROUPS.map((g) => (
        <div key={g.en} className="flex flex-col gap-0.5">
          <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.18em] text-gold-400/70">{t(lang, g.hi, g.en)}</p>
          {g.links.map((l) => {
            const active = isActive(path, l.href);
            return (
              <Link key={l.href} href={l.href} onClick={onNavigate} aria-current={active ? "page" : undefined}
                className={`group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] transition ${active
                  ? "bg-white/[0.07] font-medium text-white" : "text-white/60 hover:bg-white/[0.04] hover:text-white"}`}>
                {active && <span aria-hidden className="absolute inset-y-1.5 -left-3 w-[3px] rounded-r-full bg-gold-400" />}
                <Icon name={l.icon} className={`h-[18px] w-[18px] ${active ? "text-gold-400" : "text-white/45 group-hover:text-white/80"}`} />
                {label(lang, l)}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
