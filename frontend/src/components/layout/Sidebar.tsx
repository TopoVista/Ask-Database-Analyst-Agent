"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import {
  LayoutDashboard, History, Database, Sigma, FileSpreadsheet,
  FlaskConical, Brain, BarChart3, GitCompareArrows, HardDrive,
  ShieldCheck, GitMerge, ClipboardCheck, GitPullRequestArrow,
  FileCheck2, Network, Siren, ChevronLeft, ChevronRight, Zap,
} from "lucide-react";
import { useState } from "react";

const NAV_GROUPS = [
  {
    label: "Core",
    items: [
      { href: "/dashboard",  label: "Chat",        icon: LayoutDashboard, description: "Run analysis",        color: "accent" },
      { href: "/history",    label: "History",     icon: History,         description: "Previous sessions",   color: "blue" },
      { href: "/connections",label: "Connections", icon: Database,        description: "Database access",     color: "blue" },
      { href: "/sources",    label: "Data Sources",icon: HardDrive,       description: "Immutable history",   color: "blue" },
      { href: "/schema",     label: "Schema",      icon: Sigma,           description: "Inspect tables",      color: "blue" },
      { href: "/datasets",   label: "Datasets",    icon: FileSpreadsheet, description: "Upload & profile",    color: "blue" },
    ],
  },
  {
    label: "Verification",
    items: [
      { href: "/replay",           label: "Replay Lab",       icon: GitCompareArrows,  description: "Reconstruct metrics",   color: "purple" },
      { href: "/dataset-diff",     label: "Dataset Diff",     icon: GitCompareArrows,  description: "Compare versions",      color: "purple" },
      { href: "/sql-regression",   label: "SQL Regression",   icon: ShieldCheck,       description: "Gate SQL changes",      color: "purple" },
      { href: "/join-audit",       label: "Join Auditor",     icon: GitMerge,          description: "Profile cardinality",   color: "purple" },
      { href: "/contracts",        label: "Contracts",        icon: ClipboardCheck,    description: "Data invariants",       color: "purple" },
      { href: "/shadow-runs",      label: "Shadow Runs",      icon: GitPullRequestArrow,description: "Gate candidates",      color: "purple" },
    ],
  },
  {
    label: "Intelligence",
    items: [
      { href: "/decision-receipts",label: "Decision Receipts",icon: FileCheck2, description: "Verify evidence",       color: "green" },
      { href: "/incidents",        label: "Incidents",        icon: Siren,      description: "Evidence incidents",    color: "green" },
      { href: "/lineage",          label: "Lineage",          icon: Network,    description: "Metric dependencies",   color: "green" },
      { href: "/simulation",       label: "Simulation",       icon: FlaskConical,description: "What-if analysis",    color: "green" },
      { href: "/specialists",      label: "Specialists",      icon: Brain,      description: "Agent skills",         color: "green" },
      { href: "/evaluation",       label: "Evaluation",       icon: BarChart3,  description: "Benchmarks & audits",  color: "green" },
    ],
  },
];

const COLOR_MAP: Record<string, { icon: string; ring: string; glow: string }> = {
  accent: {
    icon: "border-accent/30 bg-accent/15 text-accent",
    ring: "shadow-[0_0_16px_rgba(252,185,60,0.3)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_0_20px_rgba(252,185,60,0.08)]",
  },
  blue: {
    icon: "border-blue/30 bg-blue/12 text-blue",
    ring: "shadow-[0_0_16px_rgba(96,165,250,0.25)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(96,165,250,0.06)]",
  },
  purple: {
    icon: "border-purple/30 bg-purple/12 text-purple",
    ring: "shadow-[0_0_16px_rgba(167,139,250,0.25)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(167,139,250,0.06)]",
  },
  green: {
    icon: "border-success/30 bg-success/12 text-success",
    ring: "shadow-[0_0_16px_rgba(74,222,128,0.25)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(74,222,128,0.06)]",
  },
};

export function Sidebar() {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);

  return (
    <aside
      className={cn(
        "relative hidden shrink-0 flex-col border-r border-white/8 lg:flex",
        "bg-[rgba(8,12,24,0.88)] backdrop-blur-2xl transition-[width] duration-300 ease-in-out",
        collapsed ? "w-[72px]" : "w-72"
      )}
    >
      {/* Top brand strip */}
      <div className={cn(
        "flex items-center border-b border-white/8 px-4 py-5",
        collapsed ? "justify-center" : "justify-between"
      )}>
        {!collapsed && (
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-accent/30 bg-accent/15 shadow-glow-accent">
              <Zap className="h-4 w-4 text-accent" />
            </div>
            <div>
              <p className="text-sm font-semibold text-fg">MetricTrace</p>
              <p className="text-[9px] uppercase tracking-[0.22em] text-muted-fg">Time travel</p>
            </div>
          </div>
        )}
        {collapsed && (
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-accent/30 bg-accent/15 shadow-glow-accent">
            <Zap className="h-4 w-4 text-accent" />
          </div>
        )}
        <button
          onClick={() => setCollapsed(!collapsed)}
          className={cn(
            "flex h-6 w-6 items-center justify-center rounded-lg border border-white/10 bg-white/5 text-muted-fg transition hover:border-white/18 hover:bg-white/10 hover:text-fg",
            collapsed && "absolute -right-3 top-6 z-10 h-6 w-6 shadow-card"
          )}
        >
          {collapsed
            ? <ChevronRight className="h-3 w-3" />
            : <ChevronLeft className="h-3 w-3" />}
        </button>
      </div>

      {/* Nav groups */}
      <nav className="flex-1 overflow-y-auto overflow-x-hidden py-4 [scrollbar-width:none]">
        {NAV_GROUPS.map((group) => (
          <div key={group.label} className="mb-2">
            {!collapsed && (
              <p className="mb-1 px-5 text-[9px] font-semibold uppercase tracking-[0.28em] text-muted-fg/60">
                {group.label}
              </p>
            )}
            <div className="space-y-0.5 px-2">
              {group.items.map((item) => {
                const active = pathname === item.href;
                const Icon = item.icon;
                const c = COLOR_MAP[item.color];
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    title={collapsed ? item.label : undefined}
                    className={cn(
                      "group flex items-center gap-3 rounded-xl border px-2 py-2 transition-all duration-150",
                      active
                        ? cn("border-white/12 bg-[rgba(255,255,255,0.07)]", c.glow)
                        : "border-transparent hover:border-white/8 hover:bg-white/[0.04]"
                    )}
                  >
                    {/* Icon box */}
                    <div className={cn(
                      "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition-all",
                      active ? cn(c.icon, c.ring) : "border-white/8 bg-white/[0.04] text-muted-fg group-hover:border-white/14 group-hover:bg-white/[0.07] group-hover:text-fg"
                    )}>
                      <Icon className="h-3.5 w-3.5" />
                    </div>

                    {/* Label + description */}
                    {!collapsed && (
                      <div className="min-w-0 flex-1">
                        <span className={cn(
                          "block text-[13px] font-medium leading-none",
                          active ? "text-fg" : "text-fg/72 group-hover:text-fg"
                        )}>
                          {item.label}
                        </span>
                        <span className="mt-1 block truncate text-[11px] leading-none text-muted-fg/70">
                          {item.description}
                        </span>
                      </div>
                    )}

                    {/* Active pip */}
                    {active && !collapsed && (
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent shadow-[0_0_6px_rgba(252,185,60,0.8)]" />
                    )}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {/* Bottom mode card — only expanded */}
      {!collapsed && (
        <div className="border-t border-white/8 p-4">
          <div className="rounded-xl border border-white/8 bg-[rgba(255,255,255,0.03)] p-3">
            <div className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 animate-pulse-glow rounded-full bg-success shadow-glow-green" />
              <span className="text-[10px] uppercase tracking-[0.22em] text-muted-fg">Evidence first</span>
            </div>
            <p className="mt-2 text-[11px] leading-4 text-muted-fg/70">
              Every answer is grounded in SQL execution and immutable inputs.
            </p>
          </div>
        </div>
      )}
    </aside>
  );
}
