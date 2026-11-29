import { AuthFrame } from "@/components/auth/AuthFrame";
import { NoAuthSignUp } from "@/components/auth/NoAuthSignIn";

export const dynamic = "force-dynamic";

const hasClerkKey =
  !!process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ||
  !!process.env.CLERK_PUBLISHABLE_KEY;

export default async function SignUpCatchAllPage() {
  if (!hasClerkKey) {
    return (
      <AuthFrame>
        <NoAuthSignUp />
      </AuthFrame>
    );
  }

  const { SignUp } = await import("@clerk/nextjs");
  return (
    <AuthFrame>
      <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" afterSignUpUrl="/dashboard" />
    </AuthFrame>
  );
}
