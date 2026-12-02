import { ClerkProvider, UserButton } from "@clerk/nextjs";
import type { Metadata } from "next";
import { AppShell } from "@/components/app-shell";
import { DEMO } from "@/lib/demo-flag";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = { title: "Social Studio" };

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+Devanagari:wght@400;500;600;700&display=swap" />
      </head>
      <body>
        <Providers>
          <AppShell userSlot={DEMO ? (
            <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-medium text-amber-800">Demo data</span>
          ) : <UserButton />}>
            {children}
          </AppShell>
        </Providers>
      </body>
    </html>
  );
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  if (DEMO) return <Shell>{children}</Shell>;
  return (
    <ClerkProvider>
      <Shell>{children}</Shell>
    </ClerkProvider>
  );
}
