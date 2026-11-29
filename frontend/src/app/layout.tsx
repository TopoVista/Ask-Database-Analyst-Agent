import type { Metadata } from "next";
import { Space_Grotesk, JetBrains_Mono } from "next/font/google";
import { AppQueryProvider } from "@/components/providers/QueryProvider";
import { Toaster } from "@/components/ui/toaster";
import "./globals.css";

const spaceGrotesk = Space_Grotesk({
  subsets: ["latin"],
  variable: "--font-sans",
});

const jetBrainsMono = JetBrains_Mono({
  subsets: ["latin"],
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
      <html lang="en" className={`${spaceGrotesk.variable} ${jetBrainsMono.variable} dark`}>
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
