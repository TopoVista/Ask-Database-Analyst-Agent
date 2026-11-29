import type { Metadata } from "next";
import { IBM_Plex_Sans, IBM_Plex_Mono } from "next/font/google";
import { AppQueryProvider } from "@/components/providers/QueryProvider";
import { Toaster } from "@/components/ui/toaster";
import "./globals.css";

const plexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-sans",
});

const plexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-mono",
});

export const metadata: Metadata = {
  title: "MetricTrace",
  description: "Time travel for business metrics",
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
      <html lang="en" className={`${plexSans.variable} ${plexMono.variable} dark`}>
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
