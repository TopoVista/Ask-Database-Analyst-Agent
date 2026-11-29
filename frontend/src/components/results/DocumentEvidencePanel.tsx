"use client";

import React from "react";
import { FileText } from "lucide-react";
import type { BusinessContext, ReportedClaim } from "@/lib/api";

function ValidationBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    unverified_document_claim: "border-warning/40 bg-warning/10 text-warning",
    verified: "border-success/40 bg-success/10 text-success",
    contradicted: "border-danger/40 bg-danger/10 text-danger",
    uncertain: "border-border-strong bg-panel-secondary text-fg-secondary",
  };
  const labels: Record<string, string> = {
    unverified_document_claim: "Unverified claim",
    verified: "Verified",
    contradicted: "Contradicted",
    uncertain: "Uncertain",
  };
  const cls = styles[status] ?? styles.uncertain;
  const label = labels[status] ?? status;
  return (
    <span className={`inline-block rounded-[4px] border px-1.5 py-0.5 text-[11px] font-medium leading-none ${cls}`}>
      {label}
    </span>
  );
}

function ClaimRow({ claim }: { claim: ReportedClaim }) {
  return (
    <div className="flex flex-col gap-1.5 border-b border-border py-3 last:border-b-0">
      <div className="flex items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-[11px] text-muted-fg">{claim.claim_id}</span>
          {claim.metric_name && (
            <span className="rounded-[4px] border border-border bg-panel-secondary px-1.5 py-0.5 text-[11px] font-medium text-fg-secondary">
              {claim.metric_name}
            </span>
          )}
          {claim.numerical_value && (
            <span className="font-mono text-[13px] font-semibold tabular-num text-fg">
              {claim.numerical_value}
              {claim.unit === "%" ? "%" : ""}
            </span>
          )}
        </div>
        <div className="shrink-0">
          <ValidationBadge status={claim.validation_status} />
        </div>
      </div>
      <p className="line-clamp-3 text-[12.5px] leading-5 text-fg-secondary">
        {claim.claim_text}
      </p>
      <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-muted-fg">
        <span>p.{claim.citation.page_number}</span>
        {claim.citation.section_id && <span>· §{claim.citation.section_id}</span>}
        <span>· {claim.citation.extraction_method}</span>
        {claim.comparison_period && <span>· {claim.comparison_period}</span>}
      </div>
    </div>
  );
}

interface DocumentEvidencePanelProps {
  businessContext: BusinessContext;
  filename?: string;
  warnings?: string[];
  className?: string;
}

export function DocumentEvidencePanel({
  businessContext,
  filename,
  warnings = [],
  className = "",
}: DocumentEvidencePanelProps) {
  const {
    business_objective,
    primary_questions,
    relevant_metrics,
    time_periods,
    currency_and_units,
    reported_claims,
    potentially_relevant_capabilities,
    missing_inputs,
    ambiguities,
  } = businessContext;

  const claimsToShow = reported_claims.slice(0, 10);
  const hiddenCount = Math.max(0, reported_claims.length - claimsToShow.length);

  return (
    <div className={`flex flex-col gap-4 rounded-[6px] border border-border bg-panel p-4 ${className}`}>
      <div className="border-b border-border pb-3">
        <div className="flex items-center gap-2">
          <FileText className="h-4 w-4 shrink-0 text-accent" />
          <h3 className="truncate text-[14px] font-semibold text-fg">
            {filename ? filename : "Document evidence"}
          </h3>
        </div>
        {business_objective && (
          <p className="mt-1.5 text-[12.5px] leading-5 text-fg-secondary">
            {business_objective.slice(0, 300)}
          </p>
        )}
      </div>

      {warnings.length > 0 && (
        <div className="rounded-[4px] border border-warning/40 bg-warning/10 p-3">
          <p className="mb-1 text-[12px] font-semibold text-warning">Parsing warnings</p>
          <ul className="list-inside list-disc space-y-0.5 text-[12px] text-fg-secondary">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {(relevant_metrics.length > 0 || time_periods.length > 0 || currency_and_units.length > 0) && (
        <div className="flex flex-wrap gap-1.5">
          {relevant_metrics.slice(0, 6).map((m) => (
            <span key={m} className="rounded-[4px] border border-border bg-panel-secondary px-2 py-0.5 text-[11px] text-fg-secondary">
              {m}
            </span>
          ))}
          {time_periods.slice(0, 4).map((p) => (
            <span key={p} className="rounded-[4px] border border-border bg-panel-secondary px-2 py-0.5 font-mono text-[11px] text-muted-fg">
              {p}
            </span>
          ))}
          {currency_and_units.slice(0, 3).map((c) => (
            <span key={c} className="rounded-[4px] border border-border bg-panel-secondary px-2 py-0.5 font-mono text-[11px] text-muted-fg">
              {c}
            </span>
          ))}
        </div>
      )}

      {primary_questions.length > 0 && (
        <div className="rounded-[4px] border border-border bg-panel-secondary p-3">
          <p className="mb-1 text-[11px] font-medium text-muted-fg">Primary question</p>
          <p className="text-[12.5px] leading-5 text-fg">{primary_questions[0]}</p>
        </div>
      )}

      {claimsToShow.length > 0 && (
        <div>
          <p className="mb-1 text-[12px] font-medium text-fg">
            Reported claims{" "}
            <span className="font-normal text-muted-fg">({reported_claims.length} extracted)</span>
          </p>
          <div className="divide-y divide-border rounded-[4px] border border-border bg-bg px-3">
            {claimsToShow.map((c) => (
              <ClaimRow key={c.claim_id} claim={c} />
            ))}
          </div>
          {hiddenCount > 0 && (
            <p className="mt-2 text-center text-[11px] text-muted-fg">
              +{hiddenCount} additional claim{hiddenCount !== 1 ? "s" : ""}
            </p>
          )}
        </div>
      )}

      {potentially_relevant_capabilities.length > 0 && (
        <div>
          <p className="mb-1.5 text-[12px] font-medium text-muted-fg">Recommended capabilities</p>
          <div className="flex flex-wrap gap-1.5">
            {potentially_relevant_capabilities.map((cap) => (
              <span
                key={cap}
                className="rounded-[4px] border border-border bg-panel-secondary px-2 py-0.5 font-mono text-[11px] text-fg-secondary"
              >
                {cap}
              </span>
            ))}
          </div>
        </div>
      )}

      {missing_inputs.length > 0 && (
        <div className="rounded-[4px] border border-border bg-panel-secondary p-3">
          <p className="mb-1 text-[11px] font-medium text-muted-fg">Missing inputs for verification</p>
          <ul className="list-inside list-disc space-y-0.5 text-[12px] text-fg-secondary">
            {missing_inputs.map((m, i) => (
              <li key={i}>{m}</li>
            ))}
          </ul>
        </div>
      )}

      {ambiguities.length > 0 && (
        <div className="rounded-[4px] border border-warning/35 bg-warning/10 p-3">
          <p className="mb-1 text-[11px] font-medium text-warning">Ambiguities</p>
          <ul className="list-inside list-disc space-y-0.5 text-[12px] text-fg-secondary">
            {ambiguities.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
