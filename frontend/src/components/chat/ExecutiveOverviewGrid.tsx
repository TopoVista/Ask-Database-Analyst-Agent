"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Database,
  FileCheck2,
  FileText,
  GitCompareArrows,
  Layers,
  Paperclip,
  ShieldCheck,
  Siren,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { InvestigationMode } from "./QueryInput";

interface ExecutiveOverviewGridProps {
  hasConnection: boolean;
  mode: InvestigationMode;
  onModeChange: (mode: InvestigationMode) => void;
  onSelectPrompt: (prompt: string) => void;
  onOpenAttach: () => void;
}

const KPI_CARDS = [
  {
    label: "Capabilities Ready",
    value: "10",
    delta: "Deterministic",
    tone: "emerald",
    icon: Layers,
    spark: "M2 18 L12 14 L22 15 L32 9 L42 11 L52 5 L62 3",
  },
  {
    label: "Evidence Modes",
    value: "3",
    delta: "Doc · File · DB",
    tone: "cyan",
    icon: FileText,
    spark: "M2 16 L12 15 L22 11 L32 12 L42 7 L52 8 L62 4",
  },
  {
    label: "Verification Gates",
    value: "100%",
    delta: "Citation bound",
    tone: "blue",
    icon: ShieldCheck,
    spark: "M2 15 L12 12 L22 13 L32 10 L42 6 L52 6 L62 3",
  },
  {
    label: "DAG Budget",
    value: "6 Tasks",
    delta: "Max 2 SQL",
    tone: "purple",
    icon: Activity,
    spark: "M2 12 L12 14 L22 9 L32 11 L42 8 L52 7 L62 5",
  },
  {
    label: "Contract Guard",
    value: "Active",
    delta: "Replay + Diff",
    tone: "amber",
    icon: CheckCircle2,
    spark: "M2 17 L12 13 L22 14 L32 8 L42 9 L52 5 L62 4",
  },
] as const;

const TONE_CLASSES = {
  emerald: {
    ring: "border-emerald-400/25 bg-emerald-500/10 text-emerald-300",
    pill: "bg-emerald-500/15 text-emerald-300",
    stroke: "#34d399",
  },
  cyan: {
    ring: "border-cyan-400/25 bg-cyan-500/10 text-cyan-300",
    pill: "bg-cyan-500/15 text-cyan-300",
    stroke: "#22d3ee",
  },
  blue: {
    ring: "border-blue-400/25 bg-blue-500/10 text-blue-300",
    pill: "bg-blue-500/15 text-blue-300",
    stroke: "#60a5fa",
  },
  purple: {
    ring: "border-purple-400/25 bg-purple-500/10 text-purple-300",
    pill: "bg-purple-500/15 text-purple-300",
    stroke: "#a78bfa",
  },
  amber: {
    ring: "border-amber-400/25 bg-amber-500/10 text-amber-300",
    pill: "bg-amber-500/15 text-amber-300",
    stroke: "#fbbf24",
  },
} as const;

const WORKFLOW_ROWS = [
  {
    title: "Investigate why a KPI shifted",
    category: "Root Cause",
    status: "Ready",
    statusTone: "emerald",
    prompt: "Why did revenue change compared to the previous period?",
    action: "prompt" as const,
    icon: TrendingUp,
  },
  {
    title: "Verify claims in a PDF report",
    category: "Document OS",
    status: "No DB Needed",
    statusTone: "cyan",
    prompt: "Verify the numerical claims and metrics reported in this document.",
    action: "attach" as const,
    icon: FileCheck2,
  },
  {
    title: "Profile schema & run safe SQL",
    category: "Connected DB",
    status: "SQL Ready",
    statusTone: "blue",
    prompt: "Profile the schema and summarize key metrics across tables.",
    action: "prompt" as const,
    icon: Database,
  },
  {
    title: "Compare dataset versions for drift",
    category: "Reliability",
    status: "Deterministic",
    statusTone: "purple",
    href: "/dataset-diff",
    icon: GitCompareArrows,
  },
  {
    title: "Enforce metric contracts & alerts",
    category: "Governance",
    status: "Guarded",
    statusTone: "amber",
    href: "/contracts",
    icon: ShieldCheck,
  },
];

const CAPABILITY_BARS = [
  { name: "Document Intelligence", pct: 96, detail: "Page-cited claims & tables", color: "from-emerald-400 to-teal-400" },
  { name: "Deterministic Replay", pct: 92, detail: "Immutable snapshot execution", color: "from-cyan-400 to-blue-400" },
  { name: "SQL & Join Verification", pct: 88, detail: "Bounded read-only audit", color: "from-blue-400 to-indigo-400" },
  { name: "Metric Contracts & Diff", pct: 84, detail: "Drift & regression gates", color: "from-purple-400 to-pink-400" },
];

export function ExecutiveOverviewGrid({
  hasConnection,
  mode,
  onModeChange,
  onSelectPrompt,
  onOpenAttach,
}: ExecutiveOverviewGridProps) {
  const [activeTab, setActiveTab] = useState<"capabilities" | "pipeline" | "modes">("capabilities");

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-4 pb-4">
      {/* Top context & filter ribbon (inspired by Executive Analytics OS) */}
      <div className="bento-card flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-fg/85">
            <span className={cn("h-1.5 w-1.5 rounded-full", hasConnection ? "bg-emerald-400" : "bg-amber-400")} />
            Mode: <strong className="font-semibold text-fg">{hasConnection ? "Connected DB" : "Document-only"}</strong>
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-fg/75">
            Engine: <strong className="font-medium text-emerald-300">Deterministic + DAG</strong>
          </span>
          <div className="hidden items-center gap-1 rounded-lg border border-white/10 bg-black/25 p-0.5 sm:flex">
            {(["auto", "guided", "expert"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => onModeChange(m)}
                className={cn(
                  "rounded-md px-2 py-0.5 text-[11px] font-medium capitalize transition",
                  mode === m
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "text-muted-fg hover:text-fg",
                )}
              >
                {m}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onOpenAttach}
            className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-400/25 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/20"
          >
            <Paperclip className="h-3.5 w-3.5" />
            Upload report or CSV
          </button>
          <Link
            href="/investigations"
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-fg/85 transition hover:border-white/20 hover:bg-white/[0.08]"
          >
            Investigations
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>

      {/* 5-card Executive KPI strip with circular icon medallions + inline sparklines */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {KPI_CARDS.map((card) => {
          const Icon = card.icon;
          const tone = TONE_CLASSES[card.tone];
          return (
            <div
              key={card.label}
              className="bento-card bento-card-hover flex items-center justify-between gap-3 rounded-2xl p-3.5"
            >
              <div className="min-w-0 space-y-1.5">
                <div className="flex items-center gap-2">
                  <div className={cn("flex h-7 w-7 shrink-0 items-center justify-center rounded-full border", tone.ring)}>
                    <Icon className="h-3.5 w-3.5" />
                  </div>
                  <span className="truncate text-[11px] font-medium text-muted-fg">{card.label}</span>
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="text-xl font-bold tracking-tight tabular-nums text-fg">{card.value}</span>
                  <span className={cn("rounded-full px-1.5 py-0.5 text-[10px] font-medium", tone.pill)}>
                    {card.delta}
                  </span>
                </div>
              </div>
              <svg width="64" height="22" viewBox="0 0 64 22" className="shrink-0 opacity-90" aria-hidden="true">
                <path
                  d={card.spark}
                  fill="none"
                  stroke={tone.stroke}
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
          );
        })}
      </div>

      {/* Main Bento Analytics + AI Copilot Split */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Left/Center 8 columns: Capability Telemetry + Starter Workflows Table */}
        <div className="flex flex-col gap-4 xl:col-span-8">
          {/* Bento Card 1: Capability Coverage & Verification Breakdown */}
          <div className="bento-card rounded-2xl p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/8 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-fg">Investigation System Architecture</h3>
                <p className="text-xs text-muted-fg">Understand → Plan → Execute → Verify → Explain → Monitor</p>
              </div>
              <div className="flex items-center gap-1 rounded-xl border border-white/8 bg-black/30 p-0.5">
                {([
                  { id: "capabilities", label: "Capabilities" },
                  { id: "pipeline", label: "DAG Stages" },
                  { id: "modes", label: "Data Modes" },
                ] as const).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setActiveTab(tab.id)}
                    className={cn(
                      "rounded-lg px-2.5 py-1 text-[11px] font-medium transition",
                      activeTab === tab.id
                        ? "bg-white/10 text-emerald-300"
                        : "text-muted-fg hover:text-fg",
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            {activeTab === "capabilities" && (
              <div className="mt-4 grid grid-cols-1 gap-5 md:grid-cols-12">
                {/* Donut visual (inspired by Image 2 & 3) */}
                <div className="flex items-center justify-center gap-5 md:col-span-5">
                  <div className="relative flex h-32 w-32 shrink-0 items-center justify-center">
                    <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90">
                      <circle cx="50" cy="50" r="38" fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth="11" />
                      <circle cx="50" cy="50" r="38" fill="none" stroke="#10b981" strokeWidth="11" strokeDasharray="88 239" strokeDashoffset="0" />
                      <circle cx="50" cy="50" r="38" fill="none" stroke="#06b6d4" strokeWidth="11" strokeDasharray="68 239" strokeDashoffset="-92" />
                      <circle cx="50" cy="50" r="38" fill="none" stroke="#8b5cf6" strokeWidth="11" strokeDasharray="48 239" strokeDashoffset="-164" />
                      <circle cx="50" cy="50" r="38" fill="none" stroke="#f59e0b" strokeWidth="11" strokeDasharray="24 239" strokeDashoffset="-216" />
                    </svg>
                    <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                      <span className="text-lg font-bold tabular-nums text-fg">10</span>
                      <span className="text-[10px] text-muted-fg">Modules</span>
                    </div>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <div className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-emerald-400" /><span className="text-fg/80">Document OS</span></div>
                    <div className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-cyan-400" /><span className="text-fg/80">Replay &amp; SQL</span></div>
                    <div className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-purple-400" /><span className="text-fg/80">Contracts &amp; Diff</span></div>
                    <div className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-amber-400" /><span className="text-fg/80">Incident Guard</span></div>
                  </div>
                </div>

                {/* Horizontal driver bars (inspired by Image 2 & 3) */}
                <div className="space-y-3 md:col-span-7">
                  {CAPABILITY_BARS.map((bar) => (
                    <div key={bar.name} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-fg/90">{bar.name}</span>
                        <span className="text-[11px] text-muted-fg">{bar.detail}</span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                        <div
                          className={cn("h-full rounded-full bg-gradient-to-r", bar.color)}
                          style={{ width: `${bar.pct}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeTab === "pipeline" && (
              <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                {[
                  { step: "01 Understand", desc: "Parse PDF, CSV, Parquet, or question into BusinessContext" },
                  { step: "02 Plan", desc: "Deterministic DAG selects up to 6 bounded tasks" },
                  { step: "03 Execute", desc: "Run DuckDB, SQL, replay, and contract checks" },
                  { step: "04 Verify", desc: "Cite page numbers, SQL hashes, and snapshot digests" },
                  { step: "05 Explain", desc: "Present verified findings vs. unverified claims" },
                  { step: "06 Monitor", desc: "Schedule observations and evidence-bound incidents" },
                ].map((s) => (
                  <div key={s.step} className="rounded-xl border border-white/8 bg-white/[0.025] p-3">
                    <p className="text-xs font-semibold text-emerald-300">{s.step}</p>
                    <p className="mt-1 text-[11px] leading-relaxed text-muted-fg">{s.desc}</p>
                  </div>
                ))}
              </div>
            )}

            {activeTab === "modes" && (
              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-cyan-400/20 bg-cyan-500/[0.05] p-3">
                  <p className="text-xs font-semibold text-cyan-300">Document-Only</p>
                  <p className="mt-1 text-[11px] text-fg/75">Extract page-cited claims, ambiguities, and missing inputs with zero DB required.</p>
                </div>
                <div className="rounded-xl border border-purple-400/20 bg-purple-500/[0.05] p-3">
                  <p className="text-xs font-semibold text-purple-300">Dataset-Backed</p>
                  <p className="mt-1 text-[11px] text-fg/75">Attach CSV or Parquet files for DuckDB profiling, SQL verification, and diffing.</p>
                </div>
                <div className="rounded-xl border border-emerald-400/20 bg-emerald-500/[0.05] p-3">
                  <p className="text-xs font-semibold text-emerald-300">Connected Database</p>
                  <p className="mt-1 text-[11px] text-fg/75">Query live schemas, capture MVCC snapshots, and run historical metric replays.</p>
                </div>
              </div>
            )}
          </div>

          {/* Bento Card 2: Structured Investigation Workflows Table (inspired by Image 1 & 2) */}
          <div className="bento-card rounded-2xl p-4 sm:p-5">
            <div className="flex items-center justify-between gap-2 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-fg">Recommended Investigation Workflows</h3>
                <p className="text-xs text-muted-fg">Click any workflow to prefill your prompt or jump straight into a specialist view</p>
              </div>
              <Link href="/investigations" className="text-xs font-medium text-emerald-300 hover:underline">
                View all →
              </Link>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-white/8 text-[10px] uppercase tracking-wider text-muted-fg">
                    <th className="pb-2 font-medium">Workflow</th>
                    <th className="hidden pb-2 font-medium sm:table-cell">Domain</th>
                    <th className="pb-2 font-medium">Readiness</th>
                    <th className="pb-2 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05]">
                  {WORKFLOW_ROWS.map((row) => {
                    const Icon = row.icon;
                    const tone = TONE_CLASSES[row.statusTone as keyof typeof TONE_CLASSES];
                    return (
                      <tr key={row.title} className="group transition hover:bg-white/[0.025]">
                        <td className="py-2.5 pr-3">
                          <div className="flex items-center gap-2.5">
                            <div className={cn("flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border", tone.ring)}>
                              <Icon className="h-3.5 w-3.5" />
                            </div>
                            <span className="font-medium text-fg/90">{row.title}</span>
                          </div>
                        </td>
                        <td className="hidden py-2.5 pr-3 text-muted-fg sm:table-cell">{row.category}</td>
                        <td className="py-2.5 pr-3">
                          <span className={cn("inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold", tone.pill)}>
                            {row.status}
                          </span>
                        </td>
                        <td className="py-2.5 text-right">
                          {row.href ? (
                            <Link
                              href={row.href}
                              className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-fg/85 transition hover:border-emerald-400/30 hover:text-emerald-200"
                            >
                              Open
                              <ArrowRight className="h-3 w-3" />
                            </Link>
                          ) : (
                            <button
                              type="button"
                              onClick={() => {
                                if (row.prompt) onSelectPrompt(row.prompt);
                                if (row.action === "attach") onOpenAttach();
                              }}
                              className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-fg/85 transition hover:border-emerald-400/30 hover:text-emerald-200"
                            >
                              {row.action === "attach" ? "Attach" : "Use"}
                              <ArrowRight className="h-3 w-3" />
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* Right 4 columns: "Ask MetricTrace" AI Copilot Rail (inspired by Image 2) */}
        <div className="flex flex-col gap-4 xl:col-span-4">
          <div className="bento-card rounded-2xl p-4 sm:p-5">
            <div className="flex items-center justify-between gap-2 border-b border-white/8 pb-3">
              <div className="flex items-center gap-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-full border border-emerald-400/30 bg-emerald-500/15 text-emerald-300">
                  <Sparkles className="h-3.5 w-3.5" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-fg">Ask MetricTrace</h3>
                  <p className="text-[11px] text-muted-fg">AI Investigation Copilot</p>
                </div>
              </div>
              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                Ready
              </span>
            </div>

            <div className="mt-3.5 space-y-3">
              <div className="rounded-xl border border-white/8 bg-white/[0.03] p-3 text-xs leading-relaxed text-fg/80">
                Upload a business PDF, attach a CSV/Parquet dataset, or ask a natural-language question below. MetricTrace plans bounded deterministic checks and cites every claim.
              </div>

              <div className="flex flex-wrap gap-1.5">
                {[
                  { label: "Drill down revenue", prompt: "Why did revenue drop in the latest period? Show top drivers." },
                  { label: "Verify PDF claims", prompt: "Extract and verify all numerical claims in this document." },
                  { label: "Audit join quality", prompt: "Check key uniqueness, duplicates, and unmatched join rows." },
                ].map((chip) => (
                  <button
                    key={chip.label}
                    type="button"
                    onClick={() => onSelectPrompt(chip.prompt)}
                    className="rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-fg/80 transition hover:border-emerald-400/30 hover:bg-emerald-500/10 hover:text-emerald-200"
                  >
                    {chip.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Governance & Alert Center Quick Rail */}
          <div className="bento-card rounded-2xl p-4 sm:p-5">
            <div className="flex items-center justify-between gap-2 pb-3">
              <h3 className="text-sm font-semibold text-fg">Reliability &amp; Alert Center</h3>
              <Link href="/incidents" className="text-[11px] font-medium text-cyan-300 hover:underline">
                View all →
              </Link>
            </div>
            <div className="space-y-2">
              <Link
                href="/replay"
                className="flex items-center justify-between rounded-xl border border-white/8 bg-white/[0.025] px-3 py-2.5 text-xs transition hover:border-cyan-400/25"
              >
                <span className="font-medium text-fg/85">4-Way Historical Replay</span>
                <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-300">Lab</span>
              </Link>
              <Link
                href="/sql-regression"
                className="flex items-center justify-between rounded-xl border border-white/8 bg-white/[0.025] px-3 py-2.5 text-xs transition hover:border-purple-400/25"
              >
                <span className="font-medium text-fg/85">SQL Regression Gates</span>
                <span className="rounded bg-purple-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-purple-300">CI Gate</span>
              </Link>
              <Link
                href="/incidents"
                className="flex items-center justify-between rounded-xl border border-white/8 bg-white/[0.025] px-3 py-2.5 text-xs transition hover:border-amber-400/25"
              >
                <span className="flex items-center gap-1.5 font-medium text-fg/85">
                  <Siren className="h-3.5 w-3.5 text-amber-400" />
                  Evidence-Bound Incidents
                </span>
                <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">Monitor</span>
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
