import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const hasClerk = !!(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || process.env.CLERK_PUBLISHABLE_KEY);

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  webpack(config) {
    if (!hasClerk) {
      // Replace Clerk packages with no-op stubs so every component that
      // imports them renders safely without a ClerkProvider in scope.
      // The $ suffix makes the alias exact-match only (doesn't capture subpaths).
      config.resolve.alias["@clerk/nextjs$"] = path.resolve(
        __dirname,
        "src/lib/clerkStub.ts"
      );
      config.resolve.alias["@clerk/nextjs/server"] = path.resolve(
        __dirname,
        "src/lib/clerkServerStub.ts"
      );
    }
    return config;
  },
};

export default nextConfig;

