import { ClerkProvider, UserButton } from "@clerk/nextjs";
import type { Metadata } from "next";
import { Providers } from "./providers";

export const metadata: Metadata = { title: "Social Studio" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <ClerkProvider>
      <html lang="en">
        <body>
          <Providers>
            <header className="flex items-center justify-between border-b px-6 py-3">
              <span className="font-semibold">Social Studio</span>
              <UserButton />
            </header>
            {children}
          </Providers>
        </body>
      </html>
    </ClerkProvider>
  );
}
