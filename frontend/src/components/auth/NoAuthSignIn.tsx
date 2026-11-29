"use client";

import Link from "next/link";
import { ArrowRight, ExternalLink } from "lucide-react";

/**
 * Rendered when no Clerk keys are configured.
 * Lets developers open the dashboard directly without an auth wall.
 */
export function NoAuthSignIn() {
  return (
    <div className="flex min-h-[400px] flex-col items-center justify-center gap-5 p-8 text-center">
      <div>
        <p className="font-mono text-[11px] font-medium uppercase tracking-wider text-accent">Development mode</p>
        <h2 className="mt-2 text-2xl font-semibold text-fg">No authentication configured</h2>
        <p className="mt-2 max-w-xs text-[13.5px] leading-6 text-fg-secondary">
          Add{" "}
          <code className="rounded-[4px] border border-border bg-panel-secondary px-1.5 py-0.5 font-mono text-[12px] text-fg">
            NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY
          </code>{" "}
          to enable Clerk sign-in.
        </p>
      </div>

      <div className="flex w-full max-w-xs flex-col gap-2.5">
        <Link
          href="/dashboard"
          className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-[6px] border border-accent bg-accent px-4 text-[13px] font-medium text-accent-fg transition-colors hover:border-accent-strong hover:bg-accent-strong"
        >
          <span>Open workspace</span>
          <ArrowRight className="ml-auto h-4 w-4" />
        </Link>
        <a
          href="https://clerk.com/docs"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-[6px] border border-border bg-panel-secondary px-4 text-[13px] font-medium text-fg-secondary transition-colors hover:border-border-strong hover:text-fg"
        >
          <ExternalLink className="h-4 w-4" />
          Clerk setup docs
        </a>
      </div>

      <p className="text-[12px] text-muted-fg">Auth is enforced in production when keys are present.</p>
    </div>
  );
}

export function NoAuthSignUp() {
  return <NoAuthSignIn />;
}
