import { Sidebar } from "@/components/layout/Sidebar";
import { Header } from "@/components/layout/Header";

// Auth guard: only enforce when Clerk keys are present.
// Without keys the app renders normally (useful for visual inspection / dev).
const HAS_CLERK =
  !!(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || process.env.CLERK_PUBLISHABLE_KEY);

async function getAuthState(): Promise<{ userId: string | null }> {
  if (!HAS_CLERK) {
    return { userId: "dev-bypass" };
  }
  // Dynamically import only when the key exists — this import fails at build
  // time if the package isn't resolved, so we guard it strictly.
  try {
    const { auth } = await import("@clerk/nextjs/server");
    return auth();
  } catch {
    return { userId: "dev-bypass" };
  }
}

export default async function DashboardLayout({ children }: { children: React.ReactNode }) {
  const { userId } = await getAuthState();

  if (!userId) {
    const { redirect } = await import("next/navigation");
    redirect("/sign-in");
  }

  return (
    <div className="flex min-h-screen bg-bg text-fg">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Header />
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
