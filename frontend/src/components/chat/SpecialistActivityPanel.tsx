"use client";

import Link from "next/link";
import { Activity, Brain, CheckCircle2, Cpu, LineChart, Loader2, PanelTop, Search } from "lucide-react";

export type SpecialistCoverage = {
  id: string;
  name: string;
  capabilities: string[];
  route_mode?: "core_pipeline" | "data_eligible" | "workspace_only";
  input_requirement?: string;
  resultAvailable?: boolean;
  executionMode?: string;
};

const ICONS: Record<string, typeof Brain> = {
  time_series_forecaster: LineChart,
  anomaly_advanced: Activity,
  nlp_text_analyst: Search,
  ml_scientist: Cpu,
  causal_analyst: Brain,
  dashboard_expert: PanelTop,
};

const WORKSPACE_DESTINATIONS: Record<string, string> = {
  time_series_forecaster: "/specialists",
  anomaly_advanced: "/specialists",
  nlp_text_analyst: "/specialists",
  ml_scientist: "/specialists",
  causal_analyst: "/specialists",
  dashboard_expert: "/specialists",
};

function routeModeLabel(specialist: SpecialistCoverage) {
  if (specialist.route_mode === "core_pipeline") return "Chat stage";
  if (specialist.route_mode === "workspace_only") return "Focused workspace";
  return "Uses query evidence";
}

function executionLabel(specialist: SpecialistCoverage, isStreaming: boolean) {
  if (specialist.resultAvailable) return specialist.executionMode === "isolated_worker" ? "Completed in isolated worker" : "Completed locally";
  if (specialist.route_mode === "core_pipeline") return isStreaming ? "Core investigation stage in progress" : "Core investigation coverage selected";
  if (specialist.route_mode === "workspace_only") return "Use the dedicated workspace for this analysis";
  if (isStreaming) return "Waiting for compatible evidence";
  return "Not run: this result set was not eligible";
}

export function SpecialistActivityPanel({ specialists, isStreaming }: { specialists: SpecialistCoverage[]; isStreaming: boolean }) {
  if (!specialists.length) return null;

  return (
    <section aria-labelledby="specialist-activity-title" className="rounded-[6px] border border-border bg-panel">
      <div className="flex items-start gap-3 border-b border-border px-4 py-3">
        <Brain className="mt-0.5 h-4 w-4 shrink-0 text-info" aria-hidden="true" />
        <div>
          <h2 id="specialist-activity-title" className="text-sm font-semibold text-fg">Specialist coverage</h2>
          <p className="mt-0.5 text-xs leading-5 text-muted-fg">Selected deterministically from your question. Core roles run in chat; data specialists wait for compatible results; workspace analyses remain explicit.</p>
        </div>
      </div>
      <ul className="divide-y divide-border" role="list">
        {specialists.map((specialist) => {
          const Icon = ICONS[specialist.id] ?? Cpu;
          const completed = Boolean(specialist.resultAvailable);
          return (
            <li key={specialist.id} className="flex items-start gap-3 px-4 py-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[5px] border border-border bg-panel-secondary text-info"><Icon className="h-3.5 w-3.5" aria-hidden="true" /></span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1"><p className="text-sm font-medium text-fg">{specialist.name}</p><span className="rounded-[3px] border border-border bg-panel-secondary px-1.5 py-0.5 text-[10.5px] text-muted-fg">{routeModeLabel(specialist)}</span><span className="text-[11px] text-muted-fg">{specialist.capabilities.slice(0, 2).join(" · ") || "Pipeline role"}</span></div>
                <p className="mt-1 flex items-center gap-1.5 text-xs text-fg-secondary">{completed ? <CheckCircle2 className="h-3.5 w-3.5 text-success" aria-hidden="true" /> : isStreaming ? <Loader2 className="h-3.5 w-3.5 animate-spin text-info" aria-hidden="true" /> : <span className="h-1.5 w-1.5 rounded-full bg-muted-fg" aria-hidden="true" />}{executionLabel(specialist, isStreaming)}</p>
                {specialist.input_requirement ? <p className="mt-1.5 text-[11px] leading-4 text-muted-fg"><span className="font-medium text-fg-secondary">Needs:</span> {specialist.input_requirement}</p> : null}
                {specialist.route_mode === "workspace_only" && WORKSPACE_DESTINATIONS[specialist.id] ? <Link href={WORKSPACE_DESTINATIONS[specialist.id]} className="mt-2 inline-flex text-[11px] font-medium text-accent hover:underline">Open focused workbench</Link> : null}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
