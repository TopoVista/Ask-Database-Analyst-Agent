"use client";
import { CheckCircle2, AlertTriangle, XCircle, Info, FileText } from "lucide-react";
import { cn } from "@/lib/utils";

export interface Claim {
  text: string;
  status: "verified" | "refuted" | "unverifiable" | "partial";
  evidence?: string;
}

export interface InvestigationReportData {
  executive_summary?: string;
  evidence_status?: "strong" | "partial" | "weak" | "none";
  claims?: Claim[];
  arithmetic_checks?: Array<{ label: string; result: string; passed: boolean }>;
  limitations?: string[];
  recommendations?: string[];
}

interface Props {
  report: InvestigationReportData;
}

const CLAIM_STATUS = {
  verified: { icon: CheckCircle2, color: "text-success", label: "Verified" },
  refuted: { icon: XCircle, color: "text-danger", label: "Refuted" },
  partial: { icon: AlertTriangle, color: "text-warning", label: "Partial" },
  unverifiable: { icon: Info, color: "text-muted-fg", label: "Unverifiable" },
};

const EVIDENCE_STATUS = {
  strong: { label: "Strong Evidence", color: "text-success", bg: "bg-success/10" },
  partial: { label: "Partial Evidence", color: "text-warning", bg: "bg-warning/10" },
  weak: { label: "Weak Evidence", color: "text-danger", bg: "bg-danger/10" },
  none: { label: "No Evidence", color: "text-muted-fg", bg: "bg-panel-secondary" },
};

export function InvestigationReport({ report }: Props) {
  const evidenceCfg = report.evidence_status ? EVIDENCE_STATUS[report.evidence_status] : null;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center gap-2 border-b border-border pb-3">
        <FileText className="h-4 w-4 text-accent" strokeWidth={1.5} />
        <h3 className="text-[13px] font-semibold text-fg">Investigation Report</h3>
        {evidenceCfg && (
          <span className={cn("ml-auto rounded-[4px] px-2 py-0.5 text-[11px] font-medium", evidenceCfg.bg, evidenceCfg.color)}>
            {evidenceCfg.label}
          </span>
        )}
      </div>

      {/* Executive Summary */}
      {report.executive_summary && (
        <div className="rounded-[6px] border border-border bg-panel px-4 py-3">
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-widest text-muted-fg">Executive Summary</p>
          <p className="text-[13.5px] leading-6 text-fg">{report.executive_summary}</p>
        </div>
      )}

      {/* Claims Register */}
      {report.claims && report.claims.length > 0 && (
        <div className="rounded-[6px] border border-border bg-panel overflow-hidden">
          <div className="border-b border-border px-4 py-2">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-fg">Claims Register</p>
          </div>
          <div className="divide-y divide-border">
            {report.claims.map((claim, i) => {
              const cfg = CLAIM_STATUS[claim.status];
              const Icon = cfg.icon;
              return (
                <div key={i} className="flex items-start gap-3 px-4 py-2.5">
                  <Icon className={cn("mt-0.5 h-3.5 w-3.5 shrink-0", cfg.color)} strokeWidth={1.5} />
                  <div className="min-w-0 flex-1">
                    <p className="text-[12.5px] text-fg">{claim.text}</p>
                    {claim.evidence && (
                      <p className="mt-0.5 text-[11.5px] text-muted-fg">{claim.evidence}</p>
                    )}
                  </div>
                  <span className={cn("shrink-0 text-[11px] font-medium", cfg.color)}>{cfg.label}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Arithmetic Checks */}
      {report.arithmetic_checks && report.arithmetic_checks.length > 0 && (
        <div className="rounded-[6px] border border-border bg-panel overflow-hidden">
          <div className="border-b border-border px-4 py-2">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-fg">Arithmetic Checks</p>
          </div>
          <div className="divide-y divide-border">
            {report.arithmetic_checks.map((check, i) => (
              <div key={i} className="flex items-center gap-3 px-4 py-2">
                <span className={cn("text-[11px] font-medium", check.passed ? "text-success" : "text-danger")}>
                  {check.passed ? "PASS" : "FAIL"}
                </span>
                <span className="flex-1 text-[12.5px] text-fg">{check.label}</span>
                <span className="font-mono text-[11.5px] text-muted-fg">{check.result}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Limitations */}
      {report.limitations && report.limitations.length > 0 && (
        <div className="rounded-[6px] border border-border bg-panel px-4 py-3">
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-muted-fg">Limitations</p>
          <ul className="space-y-1">
            {report.limitations.map((lim, i) => (
              <li key={i} className="flex items-start gap-2 text-[12.5px] text-fg-secondary">
                <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-muted-fg" />
                {lim}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Recommendations */}
      {report.recommendations && report.recommendations.length > 0 && (
        <div className="rounded-[6px] border border-accent/30 bg-accent/5 px-4 py-3">
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-accent">Recommendations</p>
          <ul className="space-y-1">
            {report.recommendations.map((rec, i) => (
              <li key={i} className="flex items-start gap-2 text-[12.5px] text-fg">
                <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-accent" />
                {rec}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
