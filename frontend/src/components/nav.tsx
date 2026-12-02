"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/start", label: "Start" },
  { href: "/setup", label: "Setup" },
  { href: "/runs", label: "Agent runs" },
  { href: "/funnels", label: "Funnels" },
  { href: "/briefs", label: "Briefs" },
  { href: "/approvals", label: "Approvals" },
  { href: "/analytics", label: "Analytics" },
  { href: "/accounts", label: "Accounts" },
  { href: "/music", label: "Music" },
];

export function Nav() {
  const path = usePathname();
  return (
    <nav className="flex flex-wrap gap-1 text-sm">
      {LINKS.map((l) => {
        const active = path.startsWith(l.href);
        return (
          <Link key={l.href} href={l.href}
            className={`whitespace-nowrap rounded-md px-3 py-1.5 ${active ? "bg-neutral-900 text-white" : "text-neutral-600 hover:bg-neutral-200"}`}>
            {l.label}
          </Link>
        );
      })}
    </nav>
  );
}
