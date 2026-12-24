"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import {
  LayoutDashboard, History, Database, Sigma, FileSpreadsheet,
  FlaskConical, Brain, BarChart3, GitCompareArrows, HardDrive,
  ShieldCheck, GitMerge, ClipboardCheck, GitPullRequestArrow,
  FileCheck2, FileSearch, Network, Siren, Activity, CalendarClock, ChevronLeft, ChevronRight, ChevronDown,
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
    id: "workflow",
    label: "Metric workflow",
    tagline: "Replay, capture and verify",
    defaultOpen: true,
    items: [
      {
        href: "/replay",
        label: "Replay",
        icon: GitCompareArrows,
        color: "purple",
        tagline: "Four-way historical replay",
        what: "Re-run historical versions and definitions to attribute whether data or SQL caused a shift.",
        example: "Verify last quarter's MRR figure matches what was reported",
      },
      {
        href: "/sources",
        label: "Sources",
        icon: HardDrive,
        color: "blue",
        tagline: "Capture immutable versions",
        what: "Capture point-in-time snapshots of your tables for reproducible historical analysis.",
        example: "Snapshot orders table on the 1st of each month",
      },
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
        href: "/decision-receipts",
        label: "Evidence receipts",
        icon: FileCheck2,
        color: "green",
        tagline: "Verify decision evidence",
        what: "Create and verify integrity receipts for completed four-way replays.",
        example: "Verify the evidence behind a pricing change",
      },
      {
        href: "/system-health",
        label: "System health",
        icon: Activity,
        color: "green",
        tagline: "Inspect durable queue state",
        what: "See authorized workspace queue aggregates, including pending, running, and failed jobs without exposing job payloads.",
        example: "Check whether a queued snapshot is progressing",
      },
    ],
  },
  {
    id: "advanced-data",
    label: "Advanced · data checks",
    tagline: "Optional reliability and monitoring tools",
    defaultOpen: false,
    items: [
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
      {
        href: "/incidents",
        label: "Incidents",
        icon: Siren,
        color: "green",
        tagline: "Track metric anomalies",
        what: "Manage evidence-bound metric incidents, transitions, and linked contract failures.",
        example: "Investigate a sudden drop in conversion rate",
      },
      {
        href: "/observations",
        label: "Observation Schedules",
        icon: CalendarClock,
        color: "green",
        tagline: "Review ongoing metric checks",
        what: "Review and disable authorized recurring metric observation schedules.",
        example: "Confirm the weekly revenue observation is still active",
      },
    ],
  },
  {
    id: "advanced-analysis",
    label: "Advanced · investigations",
    tagline: "Optional AI and analysis tools",
    defaultOpen: false,
    items: [
      {
        href: "/dashboard",
        label: "AI investigation",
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

export function isNavActive(path: string, href: string) {
  return path === href || path.startsWith(href + "/");
}

const STORAGE_KEY = "metrictrace.sidebar.groups.v2";

/* ─── Tooltip (portal, viewport-clamped) ─────────────────────────── */
function NavTooltip({
  item, anchorRect,
}: {
  item: NavItem;
  anchorRect: DOMRect | null;
}) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => { setMounted(true); }, []);

  if (!mounted || !anchorRect) return null;

  const maxTop = typeof window !== "undefined" ? Math.max(12, window.innerHeight - 170) : anchorRect.top;
  const top = Math.min(anchorRect.top, maxTop);
  const left = anchorRect.right + 10;

  return createPortal(
    <div
      style={{ position: "fixed", top, left, zIndex: 9999, width: 248 }}
      className="pointer-events-none rounded-[6px] border border-border-strong bg-panel p-3.5 shadow-overlay"
    >
      <p className="text-[12px] font-semibold text-fg">{item.label}</p>
      <p className="mt-1 text-[12px] leading-5 text-fg-secondary">{item.what}</p>
      <p className="mt-2 font-mono text-[11px] text-muted-fg">{item.example}</p>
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
      initial[g.id] = Boolean(g.defaultOpen) || g.items.some((i) => isNavActive(pathname, i.href));
    }
    return initial;
  });

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      {
        const parsed = saved ? JSON.parse(saved) as Record<string, boolean> : {};
        setOpenGroups((prev) => {
          const next = { ...prev, ...parsed };
          for (const g of NAV_GROUPS) {
            if (g.items.some((i) => isNavActive(pathname, i.href))) next[g.id] = true;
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
        "no-print relative hidden h-full min-h-0 shrink-0 flex-col border-r border-border bg-bg-nav lg:flex",
        "transition-[width] duration-200 ease-out",
        collapsed ? "w-[60px]" : "w-[228px]",
      )}
    >
      {/* Top brand strip */}
      <div
        className={cn(
          "flex h-12 shrink-0 items-center border-b border-border px-3.5",
          collapsed ? "justify-center" : "justify-between",
        )}
      >
        {!collapsed && (
          <Link href="/replay" className="flex items-center gap-2.5">
            <span className="inline-block h-2.5 w-2.5 rounded-[2px] bg-accent" />
            <span className="text-[14px] font-semibold tracking-tight text-fg">MetricTrace</span>
          </Link>
        )}
        {collapsed && (
          <Link href="/replay" aria-label="MetricTrace home" className="flex h-7 w-7 items-center justify-center rounded-[4px] border border-border bg-panel">
            <span className="inline-block h-2 w-2 rounded-[1px] bg-accent" />
          </Link>
        )}
        <button
          type="button"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={cn(
            "flex h-6 w-6 items-center justify-center rounded-[4px] border border-border bg-panel text-muted-fg transition hover:border-border-strong hover:text-fg",
            collapsed && "absolute -right-3 top-3 z-10 shadow-overlay",
          )}
        >
          {collapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronLeft className="h-3.5 w-3.5" />}
        </button>
      </div>

      {/* Nav groups — independently scrollable */}
      <nav aria-label="Primary navigation" className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden py-3">
        {NAV_GROUPS.map((group) => {
          const primary = group.id === "workflow";
          const isOpen = primary || (!collapsed && Boolean(openGroups[group.id]));
          const hasActive = group.items.some((item) => isNavActive(pathname, item.href));

          return (
            <div key={group.id} className="mb-3">
              {!primary && (
                <button
                  type="button"
                  onClick={() => {
                    if (collapsed) {
                      setCollapsed(false);
                      setOpenGroups((prev) => ({ ...prev, [group.id]: true }));
                    } else toggleGroup(group.id);
                  }}
                  aria-label={group.label}
                  title={group.label}
                  aria-expanded={isOpen}
                  className={cn("flex min-h-9 w-full items-center justify-between px-3.5 py-1 text-left transition hover:text-fg", collapsed && "justify-center")}
                >
                  {!collapsed && <span
                    className={cn(
                      "text-[11px] font-medium",
                      hasActive ? "text-fg" : "text-muted-fg",
                    )}
                  >
                    {group.label}
                  </span>}
                  <ChevronDown
                    className={cn(
                      "h-3 w-3 text-muted-fg transition-transform duration-150",
                      isOpen ? "rotate-0" : "-rotate-90",
                    )}
                  />
                </button>
              )}

              {isOpen && (
                <div className="mt-0.5 space-y-0.5 px-2">
                  {group.items.map((item) => {
                    const active = isNavActive(pathname, item.href);
                    const isHovered = hovered?.href === item.href;
                    const Icon = item.icon;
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
                          aria-label={item.label}
                          aria-current={active ? "page" : undefined}
                          className={cn(
                            "group flex items-center gap-2.5 rounded-[4px] border-l-2 px-2.5 py-1.5 text-[13px] transition-colors duration-150",
                            active
                              ? "border-accent bg-panel-secondary font-medium text-fg"
                              : "border-transparent text-fg-secondary hover:bg-panel hover:text-fg",
                            collapsed && "justify-center border-l-0 px-0",
                          )}
                        >
                          <Icon
                            className={cn(
                              "h-4 w-4 shrink-0 transition-colors",
                              active ? "text-accent" : "text-muted-fg group-hover:text-fg",
                            )}
                            strokeWidth={1.6}
                          />
                          {!collapsed && <span className="truncate">{item.label}</span>}
                        </Link>

                        {isHovered && !active && (
                          <NavTooltip
                            item={item}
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
    </aside>
  );
}
