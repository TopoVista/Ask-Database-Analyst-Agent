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
import { useState, useEffect } from "react";
import { createPortal } from "react-dom";

/* ─── Nav data ────────────────────────────────────────────────────── */

const NAV_GROUPS = [
  {
    label: "Core",
    tagline: "Your everyday tools",
    items: [
      {
        href: "/dashboard",
        label: "Chat",
        icon: LayoutDashboard,
        color: "accent",
        tagline: "Ask a question, get a chart",
        what: "Type any business question in plain English. MetricTrace writes the SQL, runs it, and returns charts and a written explanation.",
        example: "\"Why did revenue drop in October?\"",
      },
      {
        href: "/history",
        label: "History",
        icon: History,
        color: "blue",
        tagline: "Browse past analyses",
        what: "Every question you've asked is saved here. Reopen any session to see the original SQL, charts, and narrative.",
        example: "Re-check last week's churn analysis",
      },
      {
        href: "/connections",
        label: "Connections",
        icon: Database,
        color: "blue",
        tagline: "Connect your database",
        what: "Add a Postgres, MySQL, Snowflake, or BigQuery connection. Without a connection, no questions can be answered.",
        example: "Connect to your production read replica",
      },
      {
        href: "/sources",
        label: "Data Sources",
        icon: HardDrive,
        color: "blue",
        tagline: "Freeze data for time-travel",
        what: "Capture point-in-time snapshots of your tables. Lets you re-run any old analysis against the exact data that existed at the time.",
        example: "Snapshot orders table on the 1st of each month",
      },
      {
        href: "/schema",
        label: "Schema",
        icon: Sigma,
        color: "blue",
        tagline: "Browse your table structure",
        what: "Explore every table, column, and data type in your connected database. Helps you understand what data is available before asking questions.",
        example: "Check which columns exist in the orders table",
      },
      {
        href: "/datasets",
        label: "Datasets",
        icon: FileSpreadsheet,
        color: "blue",
        tagline: "Upload CSV / Excel files",
        what: "Upload spreadsheets and query them alongside your database. Great for enriching SQL results with external data.",
        example: "Upload a CSV of regional sales targets",
      },
    ],
  },
  {
    label: "Verification",
    tagline: "Prove your numbers are correct",
    items: [
      {
        href: "/replay",
        label: "Replay Lab",
        icon: GitCompareArrows,
        color: "purple",
        tagline: "Reproduce any past metric",
        what: "Re-run a historical analysis using the exact frozen data from that time. Proves a reported number is still reproducible today.",
        example: "Verify last quarter's MRR figure matches what was reported",
      },
      {
        href: "/dataset-diff",
        label: "Dataset Diff",
        icon: GitCompareArrows,
        color: "purple",
        tagline: "See what changed between two snapshots",
        what: "Compare two versions of a dataset row-by-row to find added, removed, or changed records.",
        example: "Find which customer records changed after the CRM migration",
      },
      {
        href: "/sql-regression",
        label: "SQL Regression",
        icon: ShieldCheck,
        color: "purple",
        tagline: "Test SQL changes before they go live",
        what: "Run a new version of a SQL query alongside the old one and flag rows where the numbers differ.",
        example: "Verify a revenue query rewrite returns the same totals",
      },
      {
        href: "/join-audit",
        label: "Join Auditor",
        icon: GitMerge,
        color: "purple",
        tagline: "Catch bad joins that inflate numbers",
        what: "Detects joins that cause row multiplication (fan-out) or data loss — a common cause of incorrect totals in SQL.",
        example: "Check if joining orders to products is 1-to-1",
      },
      {
        href: "/contracts",
        label: "Contracts",
        icon: ClipboardCheck,
        color: "purple",
        tagline: "Set rules your data must follow",
        what: "Define data quality rules (e.g. \"revenue must never be negative\"). Get alerted when a query breaks a rule.",
        example: "Assert that daily active users is always > 0",
      },
      {
        href: "/shadow-runs",
        label: "Shadow Runs",
        icon: GitPullRequestArrow,
        color: "purple",
        tagline: "Test metric changes safely",
        what: "Run a candidate metric query in parallel with the live one to compare results before promoting it.",
        example: "Shadow-test a new LTV calculation against the current one",
      },
    ],
  },
  {
    label: "Intelligence",
    tagline: "Deeper analysis & automation",
    items: [
      {
        href: "/decision-receipts",
        label: "Decision Receipts",
        icon: FileCheck2,
        color: "green",
        tagline: "Prove what data backed a decision",
        what: "Creates an auditable record of which data, SQL, and narrative supported a business decision at a point in time.",
        example: "Document the evidence behind a pricing change",
      },
      {
        href: "/incidents",
        label: "Incidents",
        icon: Siren,
        color: "green",
        tagline: "Track metric anomalies",
        what: "Log and investigate unexpected spikes or drops in your metrics. Link each incident to the SQL evidence that explains it.",
        example: "Investigate a sudden drop in conversion rate",
      },
      {
        href: "/lineage",
        label: "Lineage",
        icon: Network,
        color: "green",
        tagline: "See how metrics depend on each other",
        what: "Visualises the upstream tables and transformations that feed into each metric. Shows what breaks if a source table changes.",
        example: "Trace which tables feed into the Revenue metric",
      },
      {
        href: "/simulation",
        label: "Simulation",
        icon: FlaskConical,
        color: "green",
        tagline: "Run \"what if\" scenarios",
        what: "Change an assumption (e.g. price, conversion rate, volume) and instantly see the projected impact on downstream metrics.",
        example: "\"What if we raised prices by 10%?\"",
      },
      {
        href: "/specialists",
        label: "Specialists",
        icon: Brain,
        color: "green",
        tagline: "Pre-built domain agents",
        what: "Purpose-built AI agents for specific domains: finance, marketing, operations. Each one knows the right questions to ask for its area.",
        example: "Run the Finance specialist to summarise P&L",
      },
      {
        href: "/evaluation",
        label: "Evaluation",
        icon: BarChart3,
        color: "green",
        tagline: "Measure how accurate the AI is",
        what: "Runs benchmark questions against your database and scores the accuracy of the generated SQL. Useful for validating the agent before trusting its answers.",
        example: "Benchmark 20 known questions and check correctness",
      },
    ],
  },
];

const COLOR_MAP: Record<string, { icon: string; ring: string; glow: string; tooltip: string }> = {
  accent: {
    icon:    "border-accent/30 bg-accent/15 text-accent",
    ring:    "shadow-[0_0_16px_rgba(252,185,60,0.3)]",
    glow:    "shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_0_20px_rgba(252,185,60,0.08)]",
    tooltip: "border-accent/20 bg-accent/5",
  },
  blue: {
    icon:    "border-blue/30 bg-blue/12 text-blue",
    ring:    "shadow-[0_0_16px_rgba(96,165,250,0.25)]",
    glow:    "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(96,165,250,0.06)]",
    tooltip: "border-blue/20 bg-blue/5",
  },
  purple: {
    icon:    "border-purple/30 bg-purple/12 text-purple",
    ring:    "shadow-[0_0_16px_rgba(167,139,250,0.25)]",
    glow:    "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(167,139,250,0.06)]",
    tooltip: "border-purple/20 bg-purple/5",
  },
  green: {
    icon:    "border-success/30 bg-success/12 text-success",
    ring:    "shadow-[0_0_16px_rgba(74,222,128,0.25)]",
    glow:    "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_0_16px_rgba(74,222,128,0.06)]",
    tooltip: "border-success/20 bg-success/5",
  },
};

/* ─── Tooltip (portal, fixed position) ───────────────────────────── */
function NavTooltip({
  item, colorKey, anchorRect,
}: {
  item: (typeof NAV_GROUPS)[0]["items"][0];
  colorKey: string;
  anchorRect: DOMRect | null;
}) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => { setMounted(true); }, []);

  if (!mounted || !anchorRect) return null;

  const c = COLOR_MAP[colorKey];
  const textColor = { accent: "text-accent", blue: "text-blue", purple: "text-purple", green: "text-success" }[colorKey] ?? "text-fg";

  const top  = anchorRect.top;
  const left = anchorRect.right + 12;

  return createPortal(
    <div
      style={{ position: "fixed", top, left, zIndex: 9999, width: 264 }}
      className={cn(
        "overflow-hidden rounded-2xl border backdrop-blur-xl shadow-card",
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

  return (
    <aside
      className={cn(
        "relative hidden shrink-0 flex-col border-r border-white/8 lg:flex",
        "bg-[rgba(8,12,24,0.88)] backdrop-blur-2xl transition-[width] duration-300 ease-in-out",
        collapsed ? "w-[72px]" : "w-72",
      )}
    >
      {/* Top brand strip */}
      <div className={cn(
        "flex items-center border-b border-white/8 px-4 py-5",
        collapsed ? "justify-center" : "justify-between",
      )}>
        {!collapsed && (
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-accent/30 bg-accent/15 shadow-glow-accent">
              <Zap className="h-4 w-4 text-accent" />
            </div>
            <div>
              <p className="text-sm font-semibold text-fg">MetricTrace</p>
              <p className="text-[9px] uppercase tracking-[0.22em] text-muted-fg">Ask. Prove. Trust.</p>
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
            collapsed && "absolute -right-3 top-6 z-10 h-6 w-6 shadow-card",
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
          <div key={group.label} className="mb-3">
            {!collapsed && (
              <div className="mb-1 px-5">
                <p className="text-[9px] font-semibold uppercase tracking-[0.28em] text-muted-fg/60">
                  {group.label}
                </p>
                <p className="text-[10px] text-muted-fg/40">{group.tagline}</p>
              </div>
            )}
            <div className="space-y-0.5 px-2">
              {group.items.map((item) => {
                const active      = pathname === item.href;
                const isHovered   = hovered?.href === item.href;
                const Icon        = item.icon;
                const c           = COLOR_MAP[item.color];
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
                        "group flex items-center gap-3 rounded-xl border px-2 py-2 transition-all duration-150",
                        active
                          ? cn("border-white/12 bg-[rgba(255,255,255,0.07)]", c.glow)
                          : "border-transparent hover:border-white/8 hover:bg-white/[0.04]",
                      )}
                    >
                      {/* Icon */}
                      <div className={cn(
                        "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition-all",
                        active
                          ? cn(c.icon, c.ring)
                          : "border-white/8 bg-white/[0.04] text-muted-fg group-hover:border-white/14 group-hover:bg-white/[0.07] group-hover:text-fg",
                      )}>
                        <Icon className="h-3.5 w-3.5" />
                      </div>

                      {/* Label + tagline */}
                      {!collapsed && (
                        <div className="min-w-0 flex-1">
                          <span className={cn(
                            "block text-[13px] font-medium leading-none",
                            active ? "text-fg" : "text-fg/72 group-hover:text-fg",
                          )}>
                            {item.label}
                          </span>
                          <span className="mt-1 block truncate text-[11px] leading-none text-muted-fg/70">
                            {item.tagline}
                          </span>
                        </div>
                      )}

                      {/* Active pip */}
                      {active && !collapsed && (
                        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent shadow-[0_0_6px_rgba(252,185,60,0.8)]" />
                      )}
                    </Link>

                    {/* Portal tooltip — only on hover, not on the active item */}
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
          </div>
        ))}
      </nav>

      {/* Bottom card */}
      {!collapsed && (
        <div className="border-t border-white/8 p-4">
          <div className="rounded-xl border border-white/8 bg-[rgba(255,255,255,0.03)] p-3">
            <div className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 animate-pulse-glow rounded-full bg-success shadow-glow-green" />
              <span className="text-[10px] uppercase tracking-[0.22em] text-muted-fg">Evidence first</span>
            </div>
            <p className="mt-2 text-[11px] leading-4 text-muted-fg/70">
              Every answer shows the SQL and data that produced it — nothing is fabricated.
            </p>
          </div>
        </div>
      )}
    </aside>
  );
}
