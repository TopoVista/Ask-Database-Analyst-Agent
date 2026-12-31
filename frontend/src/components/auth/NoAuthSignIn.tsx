"use client";

import Link from "next/link";
import { ArrowLeft, ArrowRight, ExternalLink } from "lucide-react";

/**
 * Rendered when no Clerk keys are configured.
 * Offers public examples only; private data still needs authentication.
 */
export function NoAuthSignIn() {
  return (
    <div className="flex min-h-[400px] min-w-0 flex-col items-center justify-center gap-5 px-2 py-6 text-center sm:p-8">
      <div className="w-full max-w-xs">
        <p className="font-mono text-[11px] font-medium uppercase tracking-wider text-accent">Authentication unavailable</p>
        <h2 className="mt-2 text-2xl font-semibold text-fg">No authentication configured</h2>
        <p className="mt-2 text-[13.5px] leading-6 text-fg-secondary">
          Private evidence remains unavailable until your workspace administrator configures
          <code className="mt-1 block break-all rounded-[4px] border border-border bg-panel-secondary px-1.5 py-0.5 font-mono text-[12px] text-fg">
            NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY
          </code>
          to enable Clerk sign-in.
        </p>
      </div>

      <div className="flex w-full max-w-xs flex-col gap-2.5">
        <Link
          href="/kpi-review"
          className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-[6px] border border-accent bg-accent px-4 py-2 text-[13px] font-medium text-accent-fg transition-colors hover:border-accent-strong hover:bg-accent-strong"
        >
          <span>Try local example</span>
          <ArrowRight className="ml-auto h-4 w-4 shrink-0" aria-hidden="true" />
        </Link>
        <Link
          href="/"
          className="inline-flex min-h-11 w-full items-center gap-2 rounded-[6px] border border-border bg-panel-secondary px-4 py-2 text-[13px] font-medium text-fg-secondary transition-colors hover:border-border-strong hover:text-fg"
        >
          <ArrowLeft className="h-4 w-4 shrink-0" aria-hidden="true" />
          Return to home
        </Link>
        <a
          href="https://clerk.com/docs"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 w-full items-center gap-2 rounded-[6px] border border-border bg-panel-secondary px-4 py-2 text-[13px] font-medium text-fg-secondary transition-colors hover:border-border-strong hover:text-fg"
        >
          <ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" />
          Clerk setup docs
        </a>
      </div>

      <p className="max-w-xs text-[12px] text-muted-fg">The local example uses synthetic data. It does not open a private workspace.</p>
    </div>
  );
}

export function NoAuthSignUp() {
  return <NoAuthSignIn />;
}
