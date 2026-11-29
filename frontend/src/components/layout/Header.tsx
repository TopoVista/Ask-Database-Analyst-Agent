"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, History, Database, Sigma, FileSpreadsheet,
  FlaskConical, Brain, BarChart3, GitCompareArrows, HardDrive,
  ShieldCheck, GitMerge, ClipboardCheck, GitPullRequestArrow,
  FileCheck2, Network, Siren, User,
} from "lucide-react";
import { ConnectionSelector } from "./ConnectionSelector";
import { cn } from "@/lib/utils";

import { UserButton } from "@clerk/nextjs";

// Lazy-load UserButton only when Clerk is configured
const hasClerk = typeof process !== "undefined" &&
  !!(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY);

function UserAvatar() {
  if (!hasClerk) {
    return (
      <div className="flex h-7 w-7 items-center justify-center rounded-full border border-white/14 bg-white/8">
        <User className="h-3.5 w-3.5 text-muted-fg" />
      </div>
    );
  }
  return <UserButton afterSignOutUrl="/" />;
}

const NAV_ITEMS = [
  { href: "/dashboard",          icon: LayoutDashboard,   label: "Chat" },
  { href: "/history",            icon: History,           label: "History" },
  { href: "/connections",        icon: Database,          label: "Connections" },
  { href: "/sources",            icon: HardDrive,         label: "Data Sources" },
  { href: "/schema",             icon: Sigma,             label: "Schema" },
  { href: "/datasets",           icon: FileSpreadsheet,   label: "Datasets" },
  { href: "/replay",             icon: GitCompareArrows,  label: "Replay Lab" },
  { href: "/dataset-diff",       icon: GitCompareArrows,  label: "Dataset Diff" },
  { href: "/sql-regression",     icon: ShieldCheck,       label: "SQL Regression" },
  { href: "/join-audit",         icon: GitMerge,          label: "Join Auditor" },
  { href: "/contracts",          icon: ClipboardCheck,    label: "Contracts" },
  { href: "/shadow-runs",        icon: GitPullRequestArrow,label: "Shadow Runs" },
  { href: "/decision-receipts",  icon: FileCheck2,        label: "Decision Receipts" },
  { href: "/incidents",          icon: Siren,             label: "Incidents" },
  { href: "/lineage",            icon: Network,           label: "Lineage" },
  { href: "/simulation",         icon: FlaskConical,      label: "Simulation" },
  { href: "/specialists",        icon: Brain,             label: "Specialists" },
  { href: "/evaluation",         icon: BarChart3,         label: "Evaluation" },
];

const PAGE_META: Record<string, { label: string; description: string; color: string }> = {
  "/dashboard":          { label: "Analytical workspace",   description: "Run and inspect analysis",          color: "accent" },
  "/history":            { label: "Session history",         description: "Review previous sessions",          color: "blue" },
  "/connections":        { label: "Connection management",   description: "Manage database access",            color: "blue" },
  "/sources":            { label: "Data sources",            description: "Capture immutable history",         color: "blue" },
  "/schema":             { label: "Schema explorer",         description: "Inspect connected tables",          color: "blue" },
  "/datasets":           { label: "Dataset management",      description: "Upload and profile data",           color: "blue" },
  "/replay":             { label: "Replay Lab",              description: "Reconstruct historical metrics",    color: "purple" },
  "/dataset-diff":       { label: "Dataset comparison",      description: "Compare immutable versions",        color: "purple" },
  "/sql-regression":     { label: "SQL regression gates",    description: "Gate metric SQL changes",           color: "purple" },
  "/join-audit":         { label: "Join diagnostics",        description: "Profile join cardinality",          color: "purple" },
  "/contracts":          { label: "Metric contracts",        description: "Version data invariants",           color: "purple" },
  "/shadow-runs":        { label: "Shadow execution",        description: "Gate candidate metrics",            color: "purple" },
  "/decision-receipts":  { label: "Decision evidence",       description: "Verify decision evidence",          color: "green" },
  "/incidents":          { label: "Incidents",               description: "Manage evidence-bound incidents",   color: "green" },
  "/lineage":            { label: "Versioned lineage",        description: "Trace metric dependencies",         color: "green" },
  "/simulation":         { label: "What-if simulation",      description: "Scenario analysis",                 color: "green" },
  "/specialists":        { label: "Specialist agents",        description: "Specialized agent skills",          color: "green" },
  "/evaluation":         { label: "Benchmarks & audits",     description: "Evaluation and benchmarks",         color: "green" },
};

const DOT_COLOR: Record<string, string> = {
  accent: "bg-accent shadow-[0_0_6px_rgba(252,185,60,0.8)]",
  blue:   "bg-blue shadow-[0_0_6px_rgba(96,165,250,0.8)]",
  purple: "bg-purple shadow-[0_0_6px_rgba(167,139,250,0.8)]",
  green:  "bg-success shadow-[0_0_6px_rgba(74,222,128,0.8)]",
};

export function Header() {
  const pathname = usePathname();
  const meta = PAGE_META[pathname] ?? { label: "MetricTrace", description: "Historical metric evidence", color: "accent" };

  return (
    <header className="sticky top-0 z-20 border-b border-white/8 bg-[rgba(8,12,24,0.86)] px-4 py-3 backdrop-blur-2xl md:px-6">
      <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">

        {/* Left: breadcrumb + page title */}
        <div className="flex items-center gap-4">
          <div className="flex flex-col gap-0.5">
            {/* Breadcrumb row */}
            <div className="flex items-center gap-2">
              <span className={cn("h-1.5 w-1.5 rounded-full", DOT_COLOR[meta.color])} />
              <span className="text-[10px] uppercase tracking-[0.26em] text-muted-fg">
                {meta.description}
              </span>
            </div>
            {/* Page title */}
            <h2 className="text-lg font-semibold leading-tight text-fg">{meta.label}</h2>
          </div>
        </div>

        {/* Mobile/tablet nav pills (md–lg) */}
        <nav className="hidden items-center gap-1.5 overflow-x-auto pb-0.5 [scrollbar-width:none] md:flex lg:hidden">
          {NAV_ITEMS.slice(0, 8).map(({ href, icon: Icon, label }) => (
            <Link
              key={href}
              href={href}
              className={cn(
                "inline-flex shrink-0 items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-[11px] font-medium transition-all",
                pathname === href
                  ? "border-white/16 bg-white/10 text-fg shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
                  : "border-white/8 bg-transparent text-fg/60 hover:border-white/12 hover:bg-white/6 hover:text-fg"
              )}
            >
              <Icon className="h-3 w-3" />
              {label}
            </Link>
          ))}
        </nav>

        {/* Right: controls */}
        <div className="flex items-center gap-3">
          {/* Live indicator */}
          <div className="hidden items-center gap-2 rounded-xl border border-white/8 bg-[rgba(255,255,255,0.03)] px-3 py-1.5 sm:flex">
            <span className="h-1.5 w-1.5 animate-pulse-glow rounded-full bg-success shadow-[0_0_6px_rgba(74,222,128,0.8)]" />
            <span className="text-[10px] uppercase tracking-[0.22em] text-muted-fg">Live</span>
          </div>

          <ConnectionSelector />

          {/* User avatar */}
          <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-white/10 bg-white/5">
            <UserAvatar />
          </div>
        </div>
      </div>
    </header>
  );
}
