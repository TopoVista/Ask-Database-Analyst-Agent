"use client";
import { CheckCircle2, AlertCircle, XCircle, MinusCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export interface CapabilityStatus {
  name: string;
  title: string;
  status: "completed" | "unavailable" | "failed" | "skipped" | "running";
  reason?: string;
  missing?: string[];
}

interface Props {
  capabilities: CapabilityStatus[];
}

const STATUS_CONFIG = {
  completed: { icon: CheckCircle2, color: "text-success", bg: "bg-success/10", label: "Completed" },
  running: { icon: CheckCircle2, color: "text-accent", bg: "bg-accent/10", label: "Running" },
  unavailable: { icon: MinusCircle, color: "text-warning", bg: "bg-warning/10", label: "Unavailable" },
  failed: { icon: XCircle, color: "text-danger", bg: "bg-danger/10", label: "Failed" },
  skipped: { icon: MinusCircle, color: "text-muted-fg", bg: "bg-panel-secondary", label: "Skipped" },
};

export function CapabilityStatusPanel({ capabilities }: Props) {
  if (capabilities.length === 0) return null;

  return (
    <div className="rounded-[6px] border border-border bg-panel">
      <div className="border-b border-border px-4 py-2.5">
        <h3 className="text-[12px] font-semibold text-fg-secondary uppercase tracking-widest">Capability Plan</h3>
      </div>
      <div className="divide-y divide-border">
        {capabilities.map((cap) => {
          const cfg = STATUS_CONFIG[cap.status];
          const Icon = cfg.icon;
          return (
            <div key={cap.name} className="flex items-start gap-3 px-4 py-2.5">
              <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", cfg.color)} strokeWidth={1.5} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-[13px] font-medium text-fg">{cap.title}</span>
                  <span className={cn("rounded-[3px] px-1.5 py-0.5 text-[10px] font-medium", cfg.bg, cfg.color)}>
                    {cfg.label}
                  </span>
                </div>
                {cap.reason && (
                  <p className="mt-0.5 text-[11.5px] text-muted-fg">{cap.reason}</p>
                )}
                {cap.missing && cap.missing.length > 0 && (
                  <p className="mt-0.5 text-[11px] text-warning">
                    Missing: {cap.missing.join(", ")}
                  </p>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
