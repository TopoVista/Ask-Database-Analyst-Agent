/**
 * Stub module that replaces @clerk/nextjs when no Clerk key is configured.
 * Exports the same surface area used by the app so imports don't break,
 * but every hook/component is a no-op safe to call outside ClerkProvider.
 */

// Enable functional local demos only when the operator opts in in development.
const localDemo = process.env.NODE_ENV === "development"
  && process.env.NEXT_PUBLIC_LOCAL_DEMO === "true";

// Browser CI mocks every protected request. This marker is never a real
// credential and never exists outside the explicitly enabled development demo.
const syntheticAuthFixture = localDemo && process.env.NEXT_PUBLIC_LOCAL_DEMO_AUTH_FIXTURE === "true";

export function useAuth() {
  return {
    getToken: async () => (syntheticAuthFixture ? "synthetic-local-browser-fixture" : null) as string | null,
    isLoaded: localDemo,
    userId: localDemo ? "dev-user" : null,
    isSignedIn: localDemo,
  };
}

export function useUser() {
  return { isLoaded: false, isSignedIn: false, user: null };
}

export function useSession() {
  return { isLoaded: false, isSignedIn: false, session: null };
}

export function useClerk() {
  return {};
}

export function SignIn() {
  return null;
}

export function SignUp() {
  return null;
}

export function UserButton() {
  return null;
}

export function ClerkProvider({ children }: { children: React.ReactNode }) {
  return children;
}

export function auth() {
  return { userId: null };
}

export function currentUser() {
  return null;
}
