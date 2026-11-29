"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import {
  LayoutDashboard, History, Database, Sigma, FileSpreadsheet,
  FlaskConical, Brain, BarChart3, GitCompareArrows, HardDrive,
  ShieldCheck, GitMerge, ClipboardCheck, GitPullRequestArrow,
  FileCheck2, FileSearch, Network, Siren, ChevronLeft, ChevronRight, ChevronDown, Zap,
} from "lucide-react";
import { useState, useEffect } from "react";
import { createPortal } from "react-dom";

/* ─── Nav data ────────────────────────────────────────────────────── */

export interface NavItem {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
  color: "accent" | "blue" | "purple" | "green";
  tagline: string;
  what: string;
  example: string;
}

export interface NavGroup {
  id: string;
  label: string;
  tagline: string;
  defaultOpen?: boolean;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    id: "investigate",
    label: "Investigate",
    tagline: "Business investigations & history",
    defaultOpen: true,
    items: [
      {
        href: "/dashboard",
        label: "New investigation",
        icon: LayoutDashboard,
        color: "accent",
        tagline: "Ask a question or attach files",
        what: "Launch a multimodal business investigation from documents, datasets, or a connected database.",
        example: "\"Why did revenue drop in October?\"",
      },
      {
        href: "/investigations",
        label: "Investigations",
        icon: FileSearch,
        color: "accent",
        tagline: "Structured investigation DAGs",
        what: "Create, run, and audit multi-stage business investigations with evidence-cited reports.",
        example: "Run a Q3 revenue variance investigation",
      },
      {
        href: "/history",
        label: "Investigation history",
        icon: History,
        color: "blue",
        tagline: "Browse past investigations",
        what: "Every question and investigation is saved here. Reopen any session to inspect SQL, charts, and evidence.",
        example: "Re-check last week's churn analysis",
      },
    ],
  },
  {
    id: "data",
    label: "Data",
    tagline: "Sources, snapshots & schemas",
    defaultOpen: true,
    items: [
      {
        href: "/connections",
        label: "Connections",
        icon: Database,
        color: "blue",
        tagline: "Connect your database",
        what: "Add an authorized Postgres, MySQL, Snowflake, or BigQuery connection.",
        example: "Connect to your production read replica",
      },
      {
        href: "/sources",
        label: "Data Sources",
        icon: HardDrive,
        color: "blue",
        tagline: "Capture immutable versions",
        what: "Capture point-in-time snapshots of your tables for reproducible historical analysis.",
        example: "Snapshot orders table on the 1st of each month",
      },
      {
        href: "/datasets",
        label: "Datasets",
        icon: FileSpreadsheet,
        color: "blue",
        tagline: "Upload CSV / Parquet files",
        what: "Upload tabular files and profile or query them without a hosted database.",
        example: "Upload a CSV of regional sales targets",
      },
      {
        href: "/schema",
        label: "Schema",
        icon: Sigma,
        color: "blue",
        tagline: "Browse table structures",
        what: "Explore every table, column, and data type in your connected database.",
        example: "Check which columns exist in the orders table",
      },
    ],
  },
  {
    id: "reliability",
    label: "Reliability",
    tagline: "Verify numbers & SQL changes",
    defaultOpen: false,
    items: [
      {
        href: "/replay",
        label: "Replay Lab",
        icon: GitCompareArrows,
        color: "purple",
        tagline: "Four-way historical replay",
        what: "Re-run historical versions and definitions to attribute whether data or SQL caused a shift.",
        example: "Verify last quarter's MRR figure matches what was reported",
      },
      {
        href: "/dataset-diff",
        label: "Dataset Diff",
        icon: GitCompareArrows,
        color: "purple",
        tagline: "Compare two snapshots",
        what: "Compare two immutable versions of a dataset to find added, removed, or changed records.",
        example: "Find which customer records changed after migration",
      },
      {
        href: "/sql-regression",
        label: "SQL Regression",
        icon: ShieldCheck,
        color: "purple",
        tagline: "Gate SQL changes",
        what: "Compare baseline and candidate SQL queries against immutable data with explicit thresholds.",
        example: "Verify a revenue query rewrite returns the same totals",
      },
      {
        href: "/join-audit",
        label: "Join Auditor",
        icon: GitMerge,
        color: "purple",
        tagline: "Catch fan-out & unmatched joins",
        what: "Detects joins that cause row multiplication or data loss.",
        example: "Check if joining orders to products is 1-to-1",
      },
      {
        href: "/contracts",
        label: "Contracts",
        icon: ClipboardCheck,
        color: "purple",
        tagline: "Enforce data invariants",
        what: "Define declarative data-quality rules and record verifiable PASS/FAIL evaluations.",
        example: "Assert that daily revenue is non-negative",
      },
      {
        href: "/shadow-runs",
        label: "Shadow Runs",
        icon: GitPullRequestArrow,
        color: "purple",
        tagline: "Gate & promote definitions",
        what: "Shadow-test candidate metric definitions with required contracts before atomic promotion.",
        example: "Shadow-test a new LTV calculation against the active one",
      },
      {
        href: "/lineage",
        label: "Lineage",
        icon: Network,
        color: "purple",
        tagline: "Inspect metric dependencies",
        what: "Traverse version-bound lineage graphs across source tables and metric definitions.",
        example: "Trace which tables feed into the Revenue metric",
      },
    ],
  },
  {
    id: "monitoring",
    label: "Monitoring",
    tagline: "Incidents & ongoing checks",
    defaultOpen: false,
    items: [
      {
        href: "/incidents",
        label: "Incidents",
        icon: Siren,
        color: "green",
        tagline: "Track metric anomalies",
        what: "Manage evidence-bound metric incidents, transitions, and linked contract failures.",
        example: "Investigate a sudden drop in conversion rate",
      },
    ],
  },
  {
    id: "advanced",
    label: "Advanced tools",
    tagline: "Specialists, receipts & evals",
    defaultOpen: false,
    items: [
      {
        href: "/decision-receipts",
        label: "Decision Receipts",
        icon: FileCheck2,
        color: "green",
        tagline: "Verify decision evidence",
        what: "Create and verify immutable integrity receipts for completed four-way replays.",
        example: "Verify the evidence behind a pricing change",
      },
      {
        href: "/simulation",
        label: "Simulation",
        icon: FlaskConical,
        color: "green",
        tagline: "Run \"what if\" scenarios",
        what: "Project downstream impact of controlled parameter adjustments.",
        example: "\"What if we raised prices by 10%?\"",
      },
      {
        href: "/specialists",
        label: "Specialists",
        icon: Brain,
        color: "green",
        tagline: "Inspect domain capabilities",
        what: "Invoke deterministic statistical, time-series, NLP, or ML specialists directly.",
        example: "Run anomaly scan on recent order series",
      },
      {
        href: "/evaluation",
        label: "Evaluation",
        icon: BarChart3,
        color: "green",
        tagline: "Benchmark accuracy",
        what: "Score analytical accuracy across benchmark suites.",
        example: "Verify deterministic investigation benchmarks",
      },
    ],
  },
];

const COLOR_MAP: Record<string, { icon: string; ring: string; glow: string; tooltip: string }> = {
  accent: {
    icon: "border-accent/30 bg-accent/15 text-accent",
    ring: "shadow-[0_0_16px_rgba(252,185,60,0.3)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_0_20px_rgba(252,185,60,0.08)]",
    tooltip: "border-accent/20 bg-accent/5",
  },
  blue: {
    icon: "border-blue/30 bg-blue/12 text-blue",
    ring: "shadow-[0_0_16px_rgba(96,165,250,0.25)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(96,165,250,0.06)]",
    tooltip: "border-blue/20 bg-blue/5",
  },
  purple: {
    icon: "border-purple/30 bg-purple/12 text-purple",
    ring: "shadow-[0_0_16px_rgba(167,139,250,0.25)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(167,139,250,0.06)]",
    tooltip: "border-purple/20 bg-purple/5",
  },
  green: {
    icon: "border-success/30 bg-success/12 text-success",
    ring: "shadow-[0_0_16px_rgba(74,222,128,0.25)]",
    glow: "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(74,222,128,0.06)]",
    tooltip: "border-success/20 bg-success/5",
  },
};

const STORAGE_KEY = "metrictrace.sidebar.groups.v1";

/* ─── Tooltip (portal, viewport-clamped) ─────────────────────────── */
function NavTooltip({
  item, colorKey, anchorRect,
}: {
  item: NavItem;
  colorKey: string;
  anchorRect: DOMRect | null;
}) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => { setMounted(true); }, []);

  if (!mounted || !anchorRect) return null;

  const c = COLOR_MAP[colorKey];
  const textColor = { accent: "text-accent", blue: "text-blue", purple: "text-purple", green: "text-success" }[colorKey] ?? "text-fg";

  const maxTop = typeof window !== "undefined" ? Math.max(12, window.innerHeight - 210) : anchorRect.top;
  const top = Math.min(anchorRect.top, maxTop);
  const left = anchorRect.right + 12;

  return createPortal(
    <div
      style={{ position: "fixed", top, left, zIndex: 9999, width: 264 }}
      className={cn(
        "pointer-events-none overflow-hidden rounded-2xl border backdrop-blur-xl shadow-card",
        c.tooltip,
        "bg-[rgba(14,19,36,0.97)]",
      )}
    >
      <div className="p-4">
        <p className={cn("text-[11px] font-semibold uppercase tracking-[0.2em]", textColor)}>
          {item.label}
        </p>
        <p className="mt-1 text-sm font-medium text-fg">{item.tagline}</p>
        <p className="mt-2 text-[12px] leading-5 text-fg/60">{item.what}</p>
        <div className={cn("mt-3 rounded-xl border px-3 py-2", c.tooltip)}>
          <p className="text-[10px] uppercase tracking-[0.18em] text-muted-fg/60">Example</p>
          <p className={cn("mt-0.5 text-[12px] font-medium", textColor)}>{item.example}</p>
        </div>
      </div>
    </div>,
    document.body,
  );
}

/* ─── Sidebar ─────────────────────────────────────────────────────── */
export function Sidebar() {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [hovered, setHovered] = useState<{ href: string; rect: DOMRect } | null>(null);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    for (const g of NAV_GROUPS) {
      initial[g.id] = Boolean(g.defaultOpen) || g.items.some((i) => i.href === pathname);
    }
    return initial;
  });

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as Record<string, boolean>;
        setOpenGroups((prev) => {
          const next = { ...prev, ...parsed };
          for (const g of NAV_GROUPS) {
            if (g.items.some((i) => i.href === pathname)) next[g.id] = true;
          }
          return next;
        });
      }
    } catch {
      // Ignore storage failures
    }
  }, [pathname]);

  const toggleGroup = (id: string) => {
    setOpenGroups((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage failures
      }
      return next;
    });
  };

  return (
    <aside
      className={cn(
        "no-print relative hidden h-full min-h-0 shrink-0 flex-col border-r border-white/8 lg:flex",
        "bg-[rgba(8,12,24,0.88)] backdrop-blur-2xl transition-[width] duration-300 ease-in-out",
        collapsed ? "w-[72px]" : "w-68 xl:w-72",
      )}
    >
      {/* Top brand strip */}
      <div className={cn(
        "flex shrink-0 items-center border-b border-white/8 px-4 py-4",
        collapsed ? "justify-center" : "justify-between",
      )}>
        {!collapsed && (
          <Link href="/dashboard" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-accent/30 bg-accent/15 shadow-glow-accent">
              <Zap className="h-4 w-4 text-accent" />
            </div>
            <div>
              <p className="text-sm font-semibold text-fg">MetricTrace</p>
              <p className="text-[9px] uppercase tracking-[0.22em] text-muted-fg">Investigation OS</p>
            </div>
          </Link>
        )}
        {collapsed && (
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-accent/30 bg-accent/15 shadow-glow-accent">
            <Zap className="h-4 w-4 text-accent" />
          </div>
        )}
        <button
          type="button"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={cn(
            "flex h-6 w-6 items-center justify-center rounded-lg border border-white/10 bg-white/5 text-muted-fg transition hover:border-white/18 hover:bg-white/10 hover:text-fg",
            collapsed && "absolute -right-3 top-5 z-10 h-6 w-6 shadow-card",
          )}
        >
          {collapsed ? <ChevronRight className="h-3 w-3" /> : <ChevronLeft className="h-3 w-3" />}
        </button>
      </div>

      {/* Nav groups — independently scrollable */}
      <nav aria-label="Primary navigation" className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden py-3 [scrollbar-width:thin]">
        {NAV_GROUPS.map((group) => {
          const isOpen = collapsed || Boolean(openGroups[group.id]);
          const hasActive = group.items.some((item) => item.href === pathname);

          return (
            <div key={group.id} className="mb-2">
              {!collapsed && (
                <button
                  type="button"
                  onClick={() => toggleGroup(group.id)}
                  aria-expanded={isOpen}
                  className="flex w-full items-center justify-between px-4 py-1.5 text-left transition hover:bg-white/[0.03]"
                >
                  <div>
                    <p className={cn(
                      "text-[10px] font-semibold uppercase tracking-[0.24em]",
                      hasActive ? "text-accent/90" : "text-muted-fg/75",
                    )}>
                      {group.label}
                    </p>
                    <p className="text-[10px] text-muted-fg/45">{group.tagline}</p>
                  </div>
                  <ChevronDown
                    className={cn(
                      "h-3.5 w-3.5 text-muted-fg/60 transition-transform duration-150",
                      isOpen ? "rotate-0" : "-rotate-90",
                    )}
                  />
                </button>
              )}

              {isOpen && (
                <div className="mt-1 space-y-0.5 px-2">
                  {group.items.map((item) => {
                    const active = pathname === item.href;
                    const isHovered = hovered?.href === item.href;
                    const Icon = item.icon;
                    const c = COLOR_MAP[item.color];
                    return (
                      <div
                        key={item.href}
                        className="relative"
                        onMouseEnter={(e) => {
                          const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
                          setHovered({ href: item.href, rect });
                        }}
                        onMouseLeave={() => setHovered(null)}
                      >
                        <Link
                          href={item.href}
                          className={cn(
                            "group flex items-center gap-3 rounded-xl border px-2 py-1.5 transition-all duration-150",
                            active
                              ? cn("border-emerald-400/25 bg-gradient-to-r from-emerald-500/[0.12] to-cyan-500/[0.04]", c.glow)
                              : "border-transparent hover:border-white/8 hover:bg-white/[0.04]",
                          )}
                        >
                          <div className={cn(
                            "flex h-7 w-7 shrink-0 items-center justify-center rounded-full border transition-all",
                            active
                              ? cn(c.icon, c.ring)
                              : "border-white/10 bg-white/[0.04] text-muted-fg group-hover:border-white/16 group-hover:bg-white/[0.08] group-hover:text-fg",
                          )}>
                            <Icon className="h-3.5 w-3.5" />
                          </div>

                          {!collapsed && (
                            <div className="min-w-0 flex-1">
                              <span className={cn(
                                "block text-[12.5px] font-medium leading-tight",
                                active ? "text-fg" : "text-fg/75 group-hover:text-fg",
                              )}>
                                {item.label}
                              </span>
                              <span className="block truncate text-[10.5px] leading-tight text-muted-fg/65">
                                {item.tagline}
                              </span>
                            </div>
                          )}

                          {active && !collapsed && (
                            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent shadow-[0_0_6px_rgba(252,185,60,0.8)]" />
                          )}
                        </Link>

                        {isHovered && !active && (
                          <NavTooltip
                            item={item}
                            colorKey={item.color}
                            anchorRect={hovered.rect}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </nav>

      {/* Bottom evidence card with subtle emerald/cyan ambient glow */}
      {!collapsed && (
        <div className="relative shrink-0 overflow-hidden border-t border-white/8 p-3">
          <div className="pointer-events-none absolute -bottom-8 -left-6 h-24 w-44 rounded-full bg-gradient-to-tr from-emerald-500/20 via-cyan-500/15 to-purple-500/10 blur-2xl" />
          <div className="relative rounded-xl border border-emerald-400/15 bg-[rgba(12,18,34,0.85)] p-2.5">
            <div className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 animate-pulse-glow rounded-full bg-emerald-400 shadow-glow-green" />
              <span className="text-[10px] font-medium uppercase tracking-[0.22em] text-emerald-300/90">Evidence first</span>
            </div>
            <p className="mt-1.5 text-[11px] leading-4 text-muted-fg/75">
              Every conclusion traces back to verified documents, SQL, or immutable snapshots.
            </p>
          </div>
        </div>
      )}
    </aside>
  );
}
