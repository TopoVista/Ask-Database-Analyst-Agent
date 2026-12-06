"use client";

/**
 * Re-exports useAuth from @clerk/nextjs.
 *
 * When NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY is not set, next.config.mjs aliases
 * @clerk/nextjs to src/lib/clerkStub.ts, so this resolves to a no-op hook
 * that is safe to call without a ClerkProvider. An explicit local development
 * demo may enable queries; the production stub never synthesizes a user.
 */
export { useAuth as useOptionalAuth } from "@clerk/nextjs";
