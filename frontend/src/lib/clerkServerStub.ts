/**
 * Stub for @clerk/nextjs/server.
 * Used by next.config.mjs webpack alias when no Clerk key is configured.
 */
import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

export function clerkMiddleware(_handler: unknown) {
  return (_req: NextRequest) => NextResponse.next();
}

export function auth() {
  return { userId: null, sessionId: null, getToken: async () => null };
}

export async function currentUser() {
  return null;
}
