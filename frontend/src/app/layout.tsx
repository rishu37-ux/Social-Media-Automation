import { ClerkProvider, UserButton } from "@clerk/nextjs";
import type { Metadata, Viewport } from "next";
import { AppShell } from "@/components/app-shell";
import { LocalAuthGate, LocalUserMenu } from "@/components/local-auth-gate";
import { AUTH_MODE, LocalAuthProvider } from "@/lib/auth";
import { DEMO } from "@/lib/demo-flag";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Social Studio",
  description: "AI content studio for Facebook, Instagram and YouTube",
  // Installable on a phone's home screen ("Add to Home screen"); opens full screen like an app.
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, title: "Studio", statusBarStyle: "black-translucent" },
  icons: { icon: "/icon-192.png", apple: "/apple-touch-icon.png" },
};
export const viewport: Viewport = { themeColor: "#2a0a10" };

function Html({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Playfair+Display:wght@500;600;700&family=Noto+Sans+Devanagari:wght@400;500;600&display=swap" />
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

const demoBadge = <span className="whitespace-nowrap rounded-full bg-gold-100 px-2.5 py-1 text-xs font-medium text-gold-700">Demo data</span>;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  if (DEMO) return <Html><AppShell userSlot={demoBadge}>{children}</AppShell></Html>;
  if (AUTH_MODE === "clerk")
    return (
      <ClerkProvider>
        <Html><AppShell userSlot={<UserButton />}>{children}</AppShell></Html>
      </ClerkProvider>
    );
  return (
    <Html>
      <LocalAuthProvider>
        <LocalAuthGate>
          <AppShell userSlot={<LocalUserMenu />}>{children}</AppShell>
        </LocalAuthGate>
      </LocalAuthProvider>
    </Html>
  );
}
