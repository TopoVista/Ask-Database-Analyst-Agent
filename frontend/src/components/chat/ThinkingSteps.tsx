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
  hypothesis_generation: { icon: Lightbulb, label: "Hypothesis",           color: "text-success", bg: "bg-success/10", border: "border-success/25" },
  insight_generation:    { icon: Lightbulb, label: "Insight",              color: "text-success", bg: "bg-success/10", border: "border-success/25" },
};

export function ThinkingSteps({ steps }: { steps: AgentStep[] }) {
  if (!steps.length) return null;

  return (
    <div className="max-w-4xl rounded-2xl border border-white/8 bg-[rgba(12,17,32,0.94)] shadow-card backdrop-blur-xl">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-white/8 px-5 py-4">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-blue/25 bg-blue/10">
            <Brain className="h-3.5 w-3.5 text-blue" />
          </div>
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-muted-fg">Agent reasoning</p>
            <p className="text-[12px] text-fg/55">{steps.length} step{steps.length !== 1 ? "s" : ""} completed</p>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-xl border border-blue/20 bg-blue/8 px-3 py-1.5">
          <Loader2 className="h-3.5 w-3.5 animate-spin text-blue" />
          <span className="text-[11px] font-medium text-blue">Working</span>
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
                  <div className="absolute left-[17px] top-9 w-px h-full bg-gradient-to-b from-white/10 to-transparent" />
                )}

                {/* Icon */}
                <div className={cn(
                  "relative z-10 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border transition-all",
                  isDone
                    ? "border-success/30 bg-success/10"
                    : meta
                      ? `${meta.border} ${meta.bg}`
                      : "border-white/10 bg-white/5"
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
                    <p className={cn("mb-0.5 text-[10px] font-semibold uppercase tracking-[0.2em]", isDone ? "text-success/60" : meta.color)}>
                      {meta.label}
                    </p>
                  )}
                  <p className={cn("text-[13px] leading-5", isDone ? "text-fg/50" : "text-fg/82")}>
                    {step.message}
                  </p>
                </div>

                {/* Duration or spinner */}
                {isDone
                  ? <span className="mt-1.5 shrink-0 text-[10px] text-muted-fg/40">✓</span>
                  : <Loader2 className="mt-2 h-3 w-3 shrink-0 animate-spin text-blue/60" />}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
