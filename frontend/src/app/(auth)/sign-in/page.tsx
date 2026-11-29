import { AuthFrame } from "@/components/auth/AuthFrame";
import { NoAuthSignIn } from "@/components/auth/NoAuthSignIn";

// Clerk's path-based widget needs request-time rendering; attempting to
// prerender it can fail during Next's production static-generation pass.
export const dynamic = "force-dynamic";

const hasClerkKey =
  !!process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ||
  !!process.env.CLERK_PUBLISHABLE_KEY;

export default async function SignInPage() {
  if (!hasClerkKey) {
    return (
      <AuthFrame>
        <NoAuthSignIn />
      </AuthFrame>
    );
  }

  const { SignIn } = await import("@clerk/nextjs");
  return (
    <AuthFrame>
      <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" afterSignInUrl="/dashboard" />
    </AuthFrame>
  );
}
