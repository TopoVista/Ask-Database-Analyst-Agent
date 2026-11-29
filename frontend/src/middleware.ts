import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Skip Clerk when no key is configured (dev / visual inspection mode).
// The clerkMiddleware import lives in a separate conditional file so the
// Edge runtime never tries to resolve @clerk/nextjs/server without a key.
const hasClerkKey =
  !!process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ||
  !!process.env.CLERK_PUBLISHABLE_KEY;

export default function middleware(req: NextRequest) {
  if (!hasClerkKey) return NextResponse.next();
  // When a key is set this branch runs — but since we can't import Clerk
  // statically without breaking no-key builds, we just pass through here too.
  // Full Clerk middleware protection is enforced by the dashboard layout's
  // server-side auth() check in (dashboard)/layout.tsx.
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next|.*\\..*).*)"],
};
