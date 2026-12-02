"use client";

import { useEffect } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";

export default function DashboardError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Keep diagnostics in the browser console without rendering operational details to users.
    console.error("Dashboard route failed", { digest: error.digest });
  }, [error.digest]);

  return (
    <section className="mx-auto flex min-h-full max-w-xl items-center px-6 py-16">
      <div className="w-full rounded-[6px] border border-border bg-panel p-6">
        <AlertTriangle className="h-5 w-5 text-warning" aria-hidden="true" />
        <h1 className="mt-4 text-xl font-semibold text-fg">
          This workspace could not be displayed
        </h1>
        <p className="mt-2 text-sm leading-6 text-fg-secondary">
          Your saved data has not been changed. Retry the workspace, or return
          to the investigation launcher.
        </p>
        <div className="mt-5 flex gap-3">
          <Button onClick={reset}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Try again
          </Button>
          <Button
            variant="outline"
            onClick={() => {
              window.location.href = "/dashboard";
            }}
          >
            Return to dashboard
          </Button>
        </div>
      </div>
    </section>
  );
}
