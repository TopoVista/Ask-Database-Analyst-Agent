"use client";

import Link from "next/link";
import { LayoutDashboard, History, Database, Sigma, FileSpreadsheet, FlaskConical, Brain, BarChart3, GitCompareArrows, HardDrive, ShieldCheck, GitMerge, ClipboardCheck, GitPullRequestArrow, FileCheck2, Network, Siren } from "lucide-react";
import { usePathname } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Chat", icon: LayoutDashboard },
  { href: "/history", label: "History", icon: History },
  { href: "/connections", label: "Connections", icon: Database },
  { href: "/sources", label: "Data Sources", icon: HardDrive },
  { href: "/schema", label: "Schema", icon: Sigma },
  { href: "/datasets", label: "Datasets", icon: FileSpreadsheet },
  { href: "/replay", label: "Replay Lab", icon: GitCompareArrows },
  { href: "/dataset-diff", label: "Dataset Diff", icon: GitCompareArrows },
  { href: "/sql-regression", label: "SQL Regression", icon: ShieldCheck },
  { href: "/join-audit", label: "Join Auditor", icon: GitMerge },
  { href: "/contracts", label: "Contracts", icon: ClipboardCheck },
  { href: "/shadow-runs", label: "Shadow Runs", icon: GitPullRequestArrow },
  { href: "/decision-receipts", label: "Decision Receipts", icon: FileCheck2 },
  { href: "/incidents", label: "Incidents", icon: Siren },
  { href: "/lineage", label: "Lineage", icon: Network },
  { href: "/simulation", label: "Simulation", icon: FlaskConical },
  { href: "/specialists", label: "Specialists", icon: Brain },
  { href: "/evaluation", label: "Evaluation", icon: BarChart3 },
];

const NAV_COPY: Record<string, string> = {
  "/dashboard": "Run and inspect analysis",
  "/history": "Review previous sessions",
  "/connections": "Manage database access",
  "/sources": "Capture immutable history",
  "/schema": "Inspect connected tables",
  "/datasets": "Upload and profile data",
  "/replay": "Reconstruct historical metrics",
  "/dataset-diff": "Compare immutable versions",
  "/sql-regression": "Gate metric SQL changes",
  "/join-audit": "Profile join cardinality",
  "/contracts": "Version data invariants",
  "/shadow-runs": "Gate candidate metrics",
  "/decision-receipts": "Verify decision evidence",
  "/incidents": "Manage evidence-bound incidents",
  "/lineage": "Trace metric dependencies",
  "/simulation": "What-if scenario analysis",
  "/specialists": "Specialized agent skills",
  "/evaluation": "Benchmarks and audits",
};

export function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="hidden w-80 shrink-0 border-r border-white/10 bg-[rgba(6,10,17,0.76)] px-5 py-6 backdrop-blur-xl lg:block">
      <div className="rounded-[30px] border border-white/10 bg-[linear-gradient(180deg,rgba(23,31,48,0.96),rgba(11,17,28,0.96))] p-5 shadow-glow">
        <Badge className="border-accent/20 bg-accent/10 text-accent">MetricTrace</Badge>
        <h1 className="mt-4 text-[28px] font-semibold leading-[1.1] text-fg">Time travel for business metrics</h1>
        <p className="mt-3 text-sm leading-6 text-fg/70">
          Reproduce a reported number from immutable inputs, then separate data changes from definition changes.
        </p>
        <div className="mt-5 grid grid-cols-2 gap-3">
          <div className="rounded-2xl border border-white/10 bg-white/5 px-3 py-3">
            <p className="text-[10px] uppercase tracking-[0.24em] text-muted-fg">Mode</p>
            <p className="mt-2 text-sm font-medium text-fg">Evidence first</p>
          </div>
          <div className="rounded-2xl border border-white/10 bg-white/5 px-3 py-3">
            <p className="text-[10px] uppercase tracking-[0.24em] text-muted-fg">Output</p>
            <p className="mt-2 text-sm font-medium text-fg">Exact replay</p>
          </div>
        </div>
      </div>

      <nav className="mt-6 space-y-2">
        {NAV_ITEMS.map((item) => {
          const active = pathname === item.href;
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex items-center gap-3 rounded-[22px] border px-4 py-3.5 text-sm transition-[background-color,border-color,transform,color]",
                active
                  ? "border-white/14 bg-white/10 text-fg shadow-[inset_0_1px_0_rgba(255,255,255,0.04)]"
                  : "border-white/8 bg-transparent text-fg/72 hover:border-white/10 hover:bg-white/6 hover:text-fg"
              )}
            >
              <div
                className={cn(
                  "flex h-9 w-9 items-center justify-center rounded-2xl border transition-colors",
                  active ? "border-accent/20 bg-accent/12 text-accent" : "border-white/10 bg-white/5 text-muted-fg"
                )}
              >
                <Icon className="h-4 w-4" />
              </div>
              <div>
                <span className="block font-medium">{item.label}</span>
                <span className="block text-xs text-muted-fg">{NAV_COPY[item.href]}</span>
              </div>
            </Link>
          );
        })}
      </nav>
    </aside>
  );
}
