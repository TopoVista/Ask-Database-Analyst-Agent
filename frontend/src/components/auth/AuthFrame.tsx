import type { ReactNode } from "react";
import { BrandMark } from "@/components/layout/BrandMark";

export function AuthFrame({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4 py-10">
      <div className="grid w-full max-w-5xl overflow-hidden rounded-[8px] border border-border bg-panel lg:grid-cols-[0.95fr,1.05fr]">
        <div className="hidden border-r border-border bg-bg-nav p-8 lg:flex lg:flex-col lg:justify-between">
          <div>
            <div className="flex items-center gap-2 text-base font-semibold text-fg"><span className="shrink-0 text-accent"><BrandMark size={24} /></span>MetricTrace</div>
            <h1 className="mt-5 text-[30px] font-semibold leading-tight text-fg">
              Trace the logic behind every number.
            </h1>
            <p className="mt-3 text-[14px] leading-6 text-fg-secondary">
              Connect your data source, inspect the schema, and run analytical workflows with verifiable SQL and immutable snapshots.
            </p>
          </div>

          <div className="divide-y divide-border rounded-[6px] border border-border bg-panel">
            <AuthPoint title="Schema-first planning" description="Reads table structure before writing SQL." />
            <AuthPoint title="Deterministic replay" description="Separates data drift from metric-definition changes." />
            <AuthPoint title="Evidence-cited reports" description="Results, SQL, and document citations stay in one workspace." />
          </div>
        </div>

        <div className="bg-panel p-4 md:p-6">
          <div className="mb-4 flex items-center gap-2 text-base font-semibold text-fg lg:hidden"><span className="shrink-0 text-accent"><BrandMark size={24} /></span>MetricTrace</div>
          {children}
        </div>
      </div>
    </div>
  );
}

function AuthPoint({ title, description }: { title: string; description: string }) {
  return (
    <div className="px-4 py-3.5">
      <p className="text-[13.5px] font-medium text-fg">{title}</p>
      <p className="mt-0.5 text-[12.5px] leading-5 text-muted-fg">{description}</p>
    </div>
  );
}
