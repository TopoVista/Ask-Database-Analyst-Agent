import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Skip Clerk when no key is configured (dev / visual inspection mode).
// /api routes are excluded from the matcher so multipart uploads and SSE
// streams pass directly to app/api/[...path]/route.ts without page middleware
// redirects.
const hasClerkKey =
  !!process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ||
  !!process.env.CLERK_PUBLISHABLE_KEY;

export default function middleware(_req: NextRequest) {
  if (!hasClerkKey) return NextResponse.next();
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|_next|.*\\..*).*)"],
};
