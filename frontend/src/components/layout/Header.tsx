"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, User, X, Zap } from "lucide-react";
import { UserButton } from "@clerk/nextjs";
import { ConnectionSelector } from "./ConnectionSelector";
import { NAV_GROUPS } from "./Sidebar";
import { cn } from "@/lib/utils";

const hasClerk =
  typeof process !== "undefined" && !!process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY;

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

const PAGE_META: Record<string, { label: string; description: string; color: string }> = {
  "/dashboard":         { label: "Investigation workspace", description: "Understand · Plan · Execute · Verify", color: "accent" },
  "/investigations":    { label: "Investigations",          description: "Multi-stage capability DAGs",         color: "accent" },
  "/history":           { label: "Investigation history",   description: "Review previous investigations",      color: "blue" },
  "/connections":       { label: "Connection management",   description: "Manage database access",              color: "blue" },
  "/sources":           { label: "Data sources",            description: "Capture immutable history",           color: "blue" },
  "/schema":            { label: "Schema explorer",         description: "Inspect connected tables",            color: "blue" },
  "/datasets":          { label: "Dataset management",      description: "Upload and profile data",             color: "blue" },
  "/replay":            { label: "Replay Lab",              description: "Reconstruct historical metrics",      color: "purple" },
  "/dataset-diff":      { label: "Dataset comparison",      description: "Compare immutable versions",          color: "purple" },
  "/sql-regression":    { label: "SQL regression gates",    description: "Gate metric SQL changes",             color: "purple" },
  "/join-audit":        { label: "Join diagnostics",        description: "Profile join cardinality",            color: "purple" },
  "/contracts":         { label: "Metric contracts",        description: "Version data invariants",             color: "purple" },
  "/shadow-runs":       { label: "Shadow execution",        description: "Gate candidate metrics",              color: "purple" },
  "/decision-receipts": { label: "Decision evidence",       description: "Verify decision evidence",            color: "green" },
  "/incidents":         { label: "Incidents",               description: "Manage evidence-bound incidents",     color: "green" },
  "/lineage":           { label: "Versioned lineage",       description: "Trace metric dependencies",           color: "green" },
  "/simulation":        { label: "What-if simulation",      description: "Scenario analysis",                   color: "green" },
  "/specialists":       { label: "Specialist agents",       description: "Specialized agent skills",            color: "green" },
  "/evaluation":        { label: "Benchmarks & audits",     description: "Evaluation and benchmarks",           color: "green" },
};

const DOT_COLOR: Record<string, string> = {
  accent: "bg-accent shadow-[0_0_6px_rgba(252,185,60,0.8)]",
  blue:   "bg-blue shadow-[0_0_6px_rgba(96,165,250,0.8)]",
  purple: "bg-purple shadow-[0_0_6px_rgba(167,139,250,0.8)]",
  green:  "bg-success shadow-[0_0_6px_rgba(74,222,128,0.8)]",
};

const QUICK_NAV = NAV_GROUPS.flatMap((g) => g.items).slice(0, 6);

const TOP_TABS = [
  { href: "/dashboard", label: "Workspace" },
  { href: "/investigations", label: "Investigations" },
  { href: "/replay", label: "Replay Lab" },
  { href: "/sources", label: "Data" },
  { href: "/contracts", label: "Contracts" },
  { href: "/incidents", label: "Alerts" },
];

export function Header() {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const meta = PAGE_META[pathname] ?? {
    label: "MetricTrace",
    description: "Historical metric evidence",
    color: "accent",
  };

  return (
    <>
      <header className="no-print shrink-0 z-20 border-b border-white/8 bg-[rgba(6,10,20,0.92)] px-4 py-2.5 backdrop-blur-2xl md:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Left: mobile menu toggle + breadcrumb + page title */}
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-white/10 bg-white/5 text-fg/80 transition hover:border-teal-400/30 hover:text-fg lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex flex-col gap-0.5">
              <div className="flex items-center gap-2">
                <span className={cn("h-1.5 w-1.5 rounded-full", DOT_COLOR[meta.color])} />
                <span className="text-[10px] uppercase tracking-[0.22em] text-muted-fg">
                  {meta.description}
                </span>
              </div>
              <h2 className="text-base font-semibold leading-tight text-fg sm:text-lg">{meta.label}</h2>
            </div>
          </div>

          {/* Desktop executive domain tabs (xl+) */}
          <nav className="hidden items-center gap-1 rounded-xl border border-white/8 bg-white/[0.03] p-1 xl:flex" aria-label="Primary sections">
            {TOP_TABS.map((tab) => {
              const active = pathname === tab.href || (tab.href !== "/dashboard" && pathname.startsWith(tab.href));
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={cn(
                    "rounded-lg px-3 py-1.5 text-xs font-medium transition-all",
                    active
                      ? "bg-gradient-to-r from-emerald-500/20 to-cyan-500/15 text-emerald-300 shadow-[inset_0_1px_0_rgba(255,255,255,0.1)] ring-1 ring-emerald-400/30"
                      : "text-fg/65 hover:bg-white/[0.05] hover:text-fg",
                  )}
                >
                  {tab.label}
                </Link>
              );
            })}
          </nav>

          {/* Tablet quick nav pills (md–lg) */}
          <nav className="hidden items-center gap-1.5 overflow-x-auto pb-0.5 [scrollbar-width:none] md:flex lg:hidden">
            {QUICK_NAV.map(({ href, icon: Icon, label }) => (
              <Link
                key={href}
                href={href}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-[11px] font-medium transition-all",
                  pathname === href
                    ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"
                    : "border-white/8 bg-transparent text-fg/60 hover:border-white/12 hover:bg-white/6 hover:text-fg",
                )}
              >
                <Icon className="h-3 w-3" />
                {label}
              </Link>
            ))}
          </nav>

          {/* Right: controls */}
          <div className="flex items-center gap-2.5">
            <div className="hidden items-center gap-2 rounded-xl border border-emerald-400/20 bg-emerald-500/[0.06] px-3 py-1.5 sm:flex">
              <span className="h-1.5 w-1.5 animate-pulse-glow rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)]" />
              <span className="text-[10px] font-medium uppercase tracking-[0.2em] text-emerald-300">Live OS</span>
            </div>

            <ConnectionSelector />

            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-white/10 bg-white/5">
              <UserAvatar />
            </div>
          </div>
        </div>
      </header>

      {/* Mobile / tablet full navigation drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col border-r border-white/10 bg-[rgba(8,12,24,0.98)]">
            <div className="flex items-center justify-between border-b border-white/8 px-4 py-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-accent/30 bg-accent/15">
                  <Zap className="h-4 w-4 text-accent" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-fg">MetricTrace</p>
                  <p className="text-[9px] uppercase tracking-[0.22em] text-muted-fg">Investigation OS</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="flex h-8 w-8 items-center justify-center rounded-xl border border-white/10 bg-white/5 text-muted-fg hover:text-fg"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <nav className="min-h-0 flex-1 overflow-y-auto p-3 space-y-4">
              {NAV_GROUPS.map((group) => (
                <div key={group.id}>
                  <p className="mb-1.5 px-2 text-[10px] font-semibold uppercase tracking-[0.24em] text-muted-fg/70">
                    {group.label}
                  </p>
                  <div className="space-y-0.5">
                    {group.items.map(({ href, label, icon: Icon }) => {
                      const active = pathname === href;
                      return (
                        <Link
                          key={href}
                          href={href}
                          onClick={() => setMobileOpen(false)}
                          className={cn(
                            "flex items-center gap-2.5 rounded-xl px-2.5 py-2 text-xs font-medium transition",
                            active
                              ? "border border-white/12 bg-white/10 text-fg"
                              : "text-fg/70 hover:bg-white/5 hover:text-fg",
                          )}
                        >
                          <Icon className="h-3.5 w-3.5 shrink-0" />
                          <span>{label}</span>
                        </Link>
                      );
                    })}
                  </div>
                </div>
              ))}
            </nav>
          </div>
        </div>
      )}
    </>
  );
}
