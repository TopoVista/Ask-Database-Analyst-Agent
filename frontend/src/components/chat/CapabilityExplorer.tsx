"use client";

import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import {
  Activity, ArrowRight, BarChart3, Brain, ClipboardCheck, Database,
  FileCheck2, FileSearch, FileSpreadsheet, FlaskConical, GitCompareArrows,
  GitMerge, HardDrive, History, LineChart, Network, PanelTop, ShieldCheck,
  Siren, Sparkles, Workflow,
} from "lucide-react";

type Capability = {
  href: string;
  title: string;
  description: string;
  needs: string;
  result: string;
  icon: LucideIcon;
};

type CapabilityGroup = {
  label: string;
  description: string;
  capabilities: Capability[];
};

const CAPABILITY_GROUPS: CapabilityGroup[] = [
  {
    label: "1. Prepare evidence",
    description: "Bring in a connection or immutable data evidence before you investigate.",
    capabilities: [
      { href: "/connections", title: "Connections", description: "Add an authorized database connection.", needs: "Database access", result: "Safe connection", icon: Database },
      { href: "/sources", title: "Data sources", description: "Capture reproducible PostgreSQL snapshots.", needs: "Saved Postgres connection", result: "Immutable versions", icon: HardDrive },
      { href: "/datasets", title: "Datasets", description: "Work from uploaded CSV or Parquet files.", needs: "CSV or Parquet", result: "Profiled data", icon: FileSpreadsheet },
      { href: "/schema", title: "Schema", description: "See tables and columns before asking questions.", needs: "Connected database", result: "Table map", icon: PanelTop },
    ],
  },
  {
    label: "2. Investigate",
    description: "Ask a question, attach a report, or run a structured evidence-led workflow.",
    capabilities: [
      { href: "/investigations", title: "Investigation workspace", description: "Plan and run a bounded multi-step investigation.", needs: "Question + optional evidence", result: "Cited report", icon: Workflow },
      { href: "/history", title: "Investigation history", description: "Reopen prior questions, SQL, results, and evidence.", needs: "Previous chat", result: "Auditable trail", icon: History },
      { href: "/specialists", title: "Specialists", description: "Run a focused forecast, anomaly, text, model, or causal analysis.", needs: "Bounded results or pasted data", result: "Specialist evidence", icon: Brain },
      { href: "/simulation", title: "Simulation", description: "Explore a controlled what-if scenario before acting.", needs: "Metric and assumption", result: "Scenario impact", icon: FlaskConical },
    ],
  },
  {
    label: "3. Verify reliability",
    description: "Use versioned evidence to determine what changed, catch regressions, and enforce rules.",
    capabilities: [
      { href: "/replay", title: "Replay Lab", description: "Separate data drift from metric-definition drift.", needs: "2 versions + 2 definitions", result: "Four-way attribution", icon: GitCompareArrows },
      { href: "/dataset-diff", title: "Dataset Diff", description: "Find row, value, and schema changes between versions.", needs: "2 dataset versions", result: "Difference evidence", icon: FileSearch },
      { href: "/sql-regression", title: "SQL Regression", description: "Compare a baseline and candidate query with explicit gates.", needs: "Version + 2 read-only queries", result: "Pass or fail", icon: ShieldCheck },
      { href: "/join-audit", title: "Join Auditor", description: "Expose fan-out, duplicate, null, and unmatched join risk.", needs: "Version + join SQL", result: "Join evidence", icon: GitMerge },
      { href: "/contracts", title: "Contracts", description: "Define and evaluate data quality invariants.", needs: "Dataset + contract", result: "Recorded rule outcome", icon: ClipboardCheck },
      { href: "/shadow-runs", title: "Shadow Runs", description: "Gate a candidate definition before a deliberate promotion.", needs: "Policy + immutable inputs", result: "Promotion-ready evidence", icon: LineChart },
      { href: "/lineage", title: "Lineage", description: "Trace metric definitions back to captured source tables.", needs: "Definition + dataset", result: "Bounded dependency graph", icon: Network },
    ],
  },
  {
    label: "4. Operate and decide",
    description: "Monitor trusted evidence, manage exceptions, and retain a verifiable decision trail.",
    capabilities: [
      { href: "/incidents", title: "Incidents", description: "Track evidence-bound failures through a controlled lifecycle.", needs: "Contract or gate evidence", result: "Incident record", icon: Siren },
      { href: "/observations", title: "Observation schedules", description: "Review recurring metric checks and disable them when needed.", needs: "Saved metric evidence", result: "Ongoing observations", icon: Activity },
      { href: "/decision-receipts", title: "Decision Receipts", description: "Verify the exact evidence behind a completed replay.", needs: "Completed replay", result: "Integrity receipt", icon: FileCheck2 },
      { href: "/evaluation", title: "Evaluation", description: "Run deterministic benchmark suites and inspect outcomes.", needs: "Evaluation suite", result: "Measured coverage", icon: BarChart3 },
    ],
  },
];

const SPECIALISTS: Array<{ title: string; signal: string; prompt: string; icon: LucideIcon }> = [
  { title: "Forecast", signal: "Forecast, trend, or seasonality", prompt: "Forecast the next period and explain the trend.", icon: LineChart },
  { title: "Anomaly", signal: "Spike, outlier, or unusual pattern", prompt: "Find anomalies and explain the strongest evidence.", icon: Activity },
  { title: "Text evidence", signal: "Feedback, comments, or reviews", prompt: "Analyze sentiment and recurring themes in customer feedback.", icon: FileSearch },
  { title: "Drivers", signal: "Prediction, model, or driver", prompt: "Identify the strongest drivers of this metric change.", icon: BarChart3 },
  { title: "Causal impact", signal: "Cause, effect, or intervention", prompt: "Estimate the effect of the campaign and state the limitations.", icon: Workflow },
  { title: "Dashboard", signal: "Chart or dashboard request", prompt: "Recommend the clearest dashboard for this metric investigation.", icon: PanelTop },
];

export function CapabilityExplorer({ onDraftPrompt }: { onDraftPrompt: (prompt: string) => void }) {
  return (
    <section aria-labelledby="capability-explorer-title" className="space-y-5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[6px] border border-accent/30 bg-accent/10 text-accent">
          <Sparkles className="h-4 w-4" aria-hidden="true" />
        </span>
        <div>
          <h2 id="capability-explorer-title" className="text-[15px] font-semibold text-fg">Choose the evidence path, not a feature name</h2>
          <p className="mt-0.5 max-w-2xl text-[12.5px] leading-5 text-fg-secondary">
            Each workspace states what to bring, what it checks, and the evidence it returns. Start with the outcome you need; MetricTrace keeps approval-required actions explicit.
          </p>
        </div>
      </div>

      <div className="space-y-5">
        {CAPABILITY_GROUPS.map((group) => (
          <section key={group.label} aria-label={group.label} className="rounded-[6px] border border-border bg-panel">
            <div className="border-b border-border px-4 py-3">
              <h3 className="text-[13px] font-semibold text-fg">{group.label}</h3>
              <p className="mt-0.5 text-[12px] text-muted-fg">{group.description}</p>
            </div>
            <div className="grid divide-y divide-border sm:grid-cols-2 sm:divide-x sm:divide-y-0 xl:grid-cols-4">
              {group.capabilities.map((capability) => {
                const Icon = capability.icon;
                return (
                  <Link key={capability.href} href={capability.href} className="group min-w-0 px-4 py-4 transition-colors hover:bg-panel-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                    <div className="flex items-start justify-between gap-3">
                      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[5px] border border-border bg-bg-nav text-accent"><Icon className="h-4 w-4" aria-hidden="true" /></span>
                      <ArrowRight className="mt-1 h-3.5 w-3.5 text-muted-fg transition-transform group-hover:translate-x-0.5 group-hover:text-accent" aria-hidden="true" />
                    </div>
                    <p className="mt-3 text-[13px] font-medium text-fg">{capability.title}</p>
                    <p className="mt-1 min-h-10 text-[12px] leading-5 text-fg-secondary">{capability.description}</p>
                    <dl className="mt-3 space-y-1 border-t border-border pt-2 text-[10.5px] leading-4">
                      <div className="flex gap-1.5"><dt className="shrink-0 uppercase tracking-wide text-muted-fg">Bring</dt><dd className="text-fg-secondary">{capability.needs}</dd></div>
                      <div className="flex gap-1.5"><dt className="shrink-0 uppercase tracking-wide text-muted-fg">Get</dt><dd className="text-fg-secondary">{capability.result}</dd></div>
                    </dl>
                  </Link>
                );
              })}
            </div>
          </section>
        ))}
      </div>

      <section aria-labelledby="specialist-guide-title" className="rounded-[6px] border border-border bg-panel">
        <div className="border-b border-border px-4 py-3">
          <h3 id="specialist-guide-title" className="text-[13px] font-semibold text-fg">Specialists are selected from your question</h3>
          <p className="mt-0.5 text-[12px] leading-5 text-muted-fg">Ask naturally. The chat only runs an eligible specialist after query results provide the required data shape, and it shows the selected coverage in the investigation.</p>
        </div>
        <ul className="grid divide-y divide-border sm:grid-cols-2 sm:divide-x sm:divide-y-0 lg:grid-cols-3" role="list">
          {SPECIALISTS.map((specialist) => {
            const Icon = specialist.icon;
            return (
              <li key={specialist.title}>
                <button type="button" onClick={() => onDraftPrompt(specialist.prompt)} className="group flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-panel-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-[5px] border border-border bg-bg-nav text-info"><Icon className="h-3.5 w-3.5" aria-hidden="true" /></span>
                  <span className="min-w-0"><span className="block text-[12.5px] font-medium text-fg">{specialist.title}</span><span className="mt-0.5 block text-[11.5px] leading-4 text-fg-secondary">Use when you ask about: {specialist.signal}.</span><span className="mt-2 inline-flex text-[11px] font-medium text-accent group-hover:underline">Draft example question</span></span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>
    </section>
  );
}
