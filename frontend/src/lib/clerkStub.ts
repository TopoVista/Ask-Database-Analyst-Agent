/**
 * Stub module that replaces @clerk/nextjs when no Clerk key is configured.
 * Exports the same surface area used by the app so imports don't break,
 * but every hook/component is a no-op safe to call outside ClerkProvider.
 */

export function useAuth() {
  return {
    getToken: async () => null as string | null,
    isLoaded: false as boolean,
    userId: null as string | null,
    isSignedIn: false as boolean | undefined,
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
