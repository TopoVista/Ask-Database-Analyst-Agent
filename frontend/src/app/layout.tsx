import type { Metadata } from "next";
import { AppQueryProvider } from "@/components/providers/QueryProvider";
import { Toaster } from "@/components/ui/toaster";
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./globals.css";
import "./ledger.css";

export const metadata: Metadata = {
  title: "MetricTrace",
  icons: { icon: { url: "/favicon.svg", type: "image/svg+xml" } },
  description: "Metric assurance, evidence review and business reporting reconciliation",
};

const hasClerkKey =
  !!process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ||
  !!process.env.CLERK_PUBLISHABLE_KEY;

async function MaybeClerkProvider({ children }: { children: React.ReactNode }) {
  if (!hasClerkKey) return <>{children}</>;
  const { ClerkProvider } = await import("@clerk/nextjs");
  return <ClerkProvider>{children}</ClerkProvider>;
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <MaybeClerkProvider>
      <html lang="en" className="dark">
        <body className="min-h-screen bg-bg font-sans text-fg antialiased">
          <AppQueryProvider>
            {children}
            <Toaster />
          </AppQueryProvider>
        </body>
      </html>
    </MaybeClerkProvider>
  );
}
