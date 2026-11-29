"use client";

/**
 * Re-exports useAuth from @clerk/nextjs.
 *
 * When NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY is not set, next.config.mjs aliases
 * @clerk/nextjs to src/lib/clerkStub.ts, so this resolves to a no-op hook
 * that returns { isLoaded: false, userId: null } — safe to call anywhere
 * without a ClerkProvider in scope.
 */
export { useAuth as useOptionalAuth } from "@clerk/nextjs";
