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
import { useState } from "react";
import { useChatStore } from "@/stores/chatStore";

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
        href: "/observations",
        label: "Daily metric workspace",
        icon: CalendarClock,
        color: "green",
        tagline: "Saved checks and exceptions",
        what: "Review saved checks and retained evidence, configure schedules and prepare follow-up drafts.",
        example: "Confirm the weekly revenue observation is still active",
      },
      { href: "/planner", label: "Order planner", icon: GitCompareArrows, color: "green", tagline: "Allocate confirmed supply", what: "Build a local proposed order allocation plan from finite lots and eligible lanes.", example: "Review fulfillment after a delayed supply receipt" },
      {
        href: "/system-health",
        label: "System Health",
        icon: Activity,
        color: "green",
        tagline: "Inspect durable queue state",
        what: "See authorized workspace queue aggregates, including pending, running, and failed jobs without exposing job payloads.",
        example: "Check whether a queued snapshot is progressing",
      },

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
        label: "Projects & history",
        icon: History,
        color: "blue",
        tagline: "Group and resume saved database chats",
        what: "Create a private single-database project and resume its saved SQL conversations. Connector and document-only chats are not yet saved here.",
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

const PRIMARY_PATHS = ["/observations", "/replay", "/contracts", "/decision-receipts", "/planner", "/dashboard", "/history", "/investigations", "/connections", "/sources", "/datasets"] as const;

function isCurrent(pathname: string, href: string) {
  return pathname === href || (href !== "/dashboard" && pathname.startsWith(href + "/"));
}

const ALL_ITEMS = NAV_GROUPS.flatMap((group) => group.items);
const PRIMARY = PRIMARY_PATHS.map((href) => ALL_ITEMS.find((item) => item.href === href)!);
const primaryPaths = new Set<string>(PRIMARY_PATHS);

function NavigationLink({ item, pathname, compact, onNavigate }: { item: NavItem; pathname: string; compact?: boolean; onNavigate?: () => void }) {
  const active = isCurrent(pathname, item.href);
  const Icon = item.icon;
  return (
    <Link href={item.href} onClick={() => { if (item.href === "/dashboard") useChatStore.getState().newSession(); onNavigate?.(); }} aria-current={active ? "page" : undefined}
      title={item.label} aria-label={compact ? item.label : undefined}
      className={cn("mt-nav-link", active && "mt-nav-current", compact && "mt-nav-compact")}>
      <Icon className="h-4 w-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
      {!compact && <span className="truncate">{item.href === "/dashboard" ? "New investigation" : item.label}</span>}
    </Link>
  );
}

export function WorkspaceNavigation({ compact = false, onNavigate, onExpandTools }: { compact?: boolean; onNavigate?: () => void; onExpandTools?: () => void }) {
  const pathname = usePathname();
  const activeInDirectory = ALL_ITEMS.some((item) => !primaryPaths.has(item.href) && isCurrent(pathname, item.href));
  return (
    <nav aria-label="Primary navigation" className="mt-nav-scroll">
      <div className="mt-nav-section">
        {!compact && <h2>01 / Metric assurance</h2>}
        {PRIMARY.slice(0, 4).map((item) => <NavigationLink key={item.href} item={item} pathname={pathname} compact={compact} onNavigate={onNavigate} />)}
      </div>
      <div className="mt-nav-section">
        {!compact && <h2>02 / Operations</h2>}
        {PRIMARY.slice(4, 8).map((item) => <NavigationLink key={item.href} item={item} pathname={pathname} compact={compact} onNavigate={onNavigate} />)}
      </div>
      <div className="mt-nav-section">
        {!compact && <h2>03 / Data sources</h2>}
        {PRIMARY.slice(8).map((item) => <NavigationLink key={item.href} item={item} pathname={pathname} compact={compact} onNavigate={onNavigate} />)}
      </div>
      {compact ? (
        <div className="mt-nav-section">
          {ALL_ITEMS.filter((item) => !primaryPaths.has(item.href) && isCurrent(pathname, item.href)).map((item) => <NavigationLink key={item.href} item={item} pathname={pathname} compact onNavigate={onNavigate} />)}
          <button type="button" className="mt-nav-link mt-nav-compact w-full" onClick={onExpandTools} title="Show tools" aria-label="Show tools and expand sidebar"><ChevronRight className="h-4 w-4" aria-hidden="true" /></button>
        </div>
      ) : (
        <details key={pathname} className="mt-tool-directory" open={activeInDirectory || undefined}>
          <summary>Expert tools <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" /></summary>
          <div className="mt-tool-directory-body">
            {NAV_GROUPS.map((group) => {
              const items = group.items.filter((item) => !primaryPaths.has(item.href));
              return items.length > 0 && (
                <div className="mt-nav-section" key={group.id}>
                  <h2>{group.label}</h2>
                  {items.map((item) => <NavigationLink key={item.href} item={item} pathname={pathname} onNavigate={onNavigate} />)}
                </div>
              );
            })}
          </div>
        </details>
      )}
    </nav>
  );
}

export function WorkspaceBrand({ compact = false }: { compact?: boolean }) {
  return <Link href="/observations" className="mt-brand" aria-label="MetricTrace workspace">
    <span className="mt-brand-mark" aria-hidden="true"><Activity size={23} strokeWidth={2} /></span>
    {!compact && <span>MetricTrace<small>Metric assurance</small></span>}
  </Link>;
}

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <aside className={cn("mt-sidebar no-print hidden lg:flex", collapsed && "mt-sidebar-compact")}>
      <div className="mt-sidebar-header">
        <WorkspaceBrand compact={collapsed} />
        <button type="button" className="mt-sidebar-toggle" onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed}>
          {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
        </button>
      </div>
      <WorkspaceNavigation compact={collapsed} onExpandTools={() => setCollapsed(false)} />
    </aside>
  );
}
