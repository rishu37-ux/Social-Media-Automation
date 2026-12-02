import { ClerkProvider, UserButton } from "@clerk/nextjs";
import type { Metadata } from "next";
import { LangToggle } from "@/components/lang-toggle";
import { Nav } from "@/components/nav";
import { DEMO } from "@/lib/demo-flag";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = { title: "Social Studio" };

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>
          <header className="sticky top-0 z-10 border-b bg-white">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
              <span className="whitespace-nowrap font-semibold">Social Studio</span>
              {/* On phones the nav takes its own full-width row under the brand. */}
              <div className="order-last w-full sm:order-none sm:w-auto">
                <Nav />
              </div>
              <div className="ml-auto flex items-center gap-2">
                <LangToggle />
                {DEMO ? (
                  <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-medium text-amber-800">
                    Demo data
                  </span>
                ) : (
                  <UserButton />
                )}
              </div>
            </div>
          </header>
          <div className="mx-auto max-w-6xl">{children}</div>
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
