"use client";

import Link from "next/link";
import { Zap, ArrowRight, ExternalLink } from "lucide-react";

/**
 * Rendered when no Clerk keys are configured.
 * Lets developers open the dashboard directly without an auth wall.
 */
export function NoAuthSignIn() {
  return (
    <div className="flex min-h-[420px] flex-col items-center justify-center gap-6 p-8 text-center">
      <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-accent/30 bg-accent/10">
        <Zap className="h-7 w-7 text-accent" />
      </div>

      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-accent/80">Dev mode</p>
        <h2 className="mt-2 text-2xl font-semibold text-fg">No auth configured</h2>
        <p className="mt-2 max-w-xs text-sm leading-6 text-fg/60">
          Add{" "}
          <code className="rounded bg-white/8 px-1 py-0.5 font-mono text-xs text-fg/80">
            NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY
          </code>{" "}
          to enable sign-in. For now you can jump straight to the dashboard.
        </p>
      </div>

      <div className="flex w-full max-w-xs flex-col gap-3">
        <Link
          href="/dashboard"
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-2xl border border-accent/50 bg-accent px-4 text-[13px] font-medium text-accent-fg shadow-glow-accent transition-all hover:-translate-y-0.5 hover:brightness-110"
        >
          <Zap className="h-4 w-4" />
          Open dashboard
          <ArrowRight className="ml-auto h-4 w-4" />
        </Link>
        <a
          href="https://clerk.com/docs"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-2xl border border-transparent bg-transparent px-4 text-[13px] font-medium text-fg/80 transition-all hover:border-white/8 hover:bg-white/6 hover:text-fg"
        >
          <ExternalLink className="h-4 w-4" />
          Clerk setup docs
        </a>
      </div>

      <p className="text-xs text-fg/36">Auth is enforced in production when keys are present.</p>
    </div>
  );
}

/**
 * Same as NoAuthSignIn but for the sign-up route.
 */
export function NoAuthSignUp() {
  return <NoAuthSignIn />;
}
