"use client";

import {
  BarChart2, Brain, CheckCircle, Database, Lightbulb, Loader2, Search, Cpu, Zap,
} from "lucide-react";
import type { AgentStep } from "@/types/agent";
import { cn } from "@/lib/utils";

const STEP_META: Record<string, { icon: React.ElementType; label: string; color: string; bg: string; border: string }> = {
  schema_inspection:     { icon: Database,  label: "Schema inspection",    color: "text-blue",   bg: "bg-blue/10",   border: "border-blue/25"   },
  intent_classification: { icon: Brain,     label: "Intent classification", color: "text-purple", bg: "bg-purple/10", border: "border-purple/25" },
  task_planning:         { icon: Cpu,       label: "Task planning",        color: "text-purple", bg: "bg-purple/10", border: "border-purple/25" },
  sql_generation:        { icon: Search,    label: "SQL generation",       color: "text-accent", bg: "bg-accent/10", border: "border-accent/25" },
  sql_correction:        { icon: Zap,       label: "SQL correction",       color: "text-warning", bg: "bg-warning/10", border: "border-warning/25" },
  result_analysis:       { icon: BarChart2, label: "Result analysis",      color: "text-blue",   bg: "bg-blue/10",   border: "border-blue/25"   },
  specialist_routing:    { icon: Cpu,       label: "Specialist routing",   color: "text-purple", bg: "bg-purple/10", border: "border-purple/25" },
  specialist_timeseries: { icon: BarChart2, label: "Forecast analysis",    color: "text-blue",   bg: "bg-blue/10",   border: "border-blue/25"   },
  specialist_anomaly:    { icon: Search,    label: "Anomaly analysis",     color: "text-warning", bg: "bg-warning/10", border: "border-warning/25" },
  specialist_nlp:        { icon: Brain,     label: "Text analysis",        color: "text-purple", bg: "bg-purple/10", border: "border-purple/25" },
  specialist_ml:         { icon: Cpu,       label: "Model analysis",       color: "text-info",   bg: "bg-info/10",   border: "border-info/25" },
  specialist_causal:     { icon: Lightbulb, label: "Causal analysis",      color: "text-info",   bg: "bg-info/10",   border: "border-info/25" },
  specialist_dashboard:  { icon: BarChart2, label: "Dashboard analysis",   color: "text-blue",   bg: "bg-blue/10",   border: "border-blue/25"   },
  hypothesis_generation: { icon: Lightbulb, label: "Hypothesis",           color: "text-success", bg: "bg-success/10", border: "border-success/25" },
  insight_generation:    { icon: Lightbulb, label: "Insight",              color: "text-success", bg: "bg-success/10", border: "border-success/25" },
};

export function ThinkingSteps({ steps }: { steps: AgentStep[] }) {
  if (!steps.length) return null;

  return (
    <div className="max-w-4xl rounded-[6px] border border-border bg-panel">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <Brain className="h-4 w-4 text-info" strokeWidth={1.6} />
          <div>
            <p className="text-[12px] font-medium text-fg">Agent reasoning</p>
            <p className="text-[11px] text-muted-fg">{steps.length} step{steps.length !== 1 ? "s" : ""} completed</p>
          </div>
        </div>
        <div className="flex items-center gap-1.5 rounded-[4px] border border-info/20 bg-info/8 px-2.5 py-1">
          <Loader2 className="h-3 w-3 animate-spin text-info" />
          <span className="text-[11px] font-medium text-info">Working</span>
        </div>
      </div>

      {/* Pipeline */}
      <div className="p-4">
        <div className="flex flex-col gap-2">
          {steps.map((step, index) => {
            const isDone = index < steps.length - 1;
            const meta = STEP_META[step.step];
            const Icon = meta?.icon ?? Loader2;
            const isLast = index === steps.length - 1;

            return (
              <div key={`${step.step}-${index}`} className="relative flex items-start gap-3">
                {/* Connector line */}
                {!isLast && (
                  <div className="absolute left-[17px] top-9 w-px h-full bg-border" />
                )}

                {/* Icon */}
                <div className={cn(
                  "relative z-10 flex h-9 w-9 shrink-0 items-center justify-center rounded-[6px] border transition-all",
                  isDone
                    ? "border-success/30 bg-success/10"
                    : meta
                      ? `${meta.border} ${meta.bg}`
                      : "border-border bg-panel-secondary"
                )}>
                  {isDone
                    ? <CheckCircle className="h-3.5 w-3.5 text-success" />
                    : meta
                      ? <Icon className={cn("h-3.5 w-3.5", isLast ? "animate-spin" : "", meta.color)} />
                      : <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-fg" />}
                </div>

                {/* Text */}
                <div className="flex-1 pt-1.5 pb-2">
                  {meta && (
                    <p className={cn("mb-0.5 font-mono text-[10px] uppercase tracking-[0.18em]", isDone ? "text-muted-fg" : meta.color)}>
                      {meta.label}
                    </p>
                  )}
                  <p className={cn("text-[13px] leading-5", isDone ? "text-fg-secondary" : "text-fg")}>
                    {step.message}
                  </p>
                </div>

                {/* Done check or spinner */}
                {isDone
                  ? <span className="mt-1.5 shrink-0 text-[10px] text-muted-fg">✓</span>
                  : <Loader2 className="mt-2 h-3 w-3 shrink-0 animate-spin text-info/60" />}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

