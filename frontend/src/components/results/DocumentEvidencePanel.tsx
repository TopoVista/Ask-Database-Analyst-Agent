"use client";

/**
 * DocumentEvidencePanel — renders structured BusinessContext evidence from a
 * document upload.  Shows reported claims with page citations, validation
 * status badges, missing inputs, and recommended capability chips.
 *
 * Clearly distinguishes unverified document claims from verified DB observations.
 */

import React from "react";
import type { BusinessContext, ReportedClaim } from "@/lib/api";

// ── Validation badge ──────────────────────────────────────────────────────────

function ValidationBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    unverified_document_claim:
      "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300",
    verified:
      "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
    contradicted:
      "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300",
    uncertain:
      "bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-300",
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
    <span className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold leading-none ${cls}`}>
      {label}
    </span>
  );
}

// ── Direction icon ────────────────────────────────────────────────────────────

function DirectionIcon({ direction }: { direction: string }) {
  if (direction === "increase") {
    return <span className="text-emerald-500 text-xs" aria-label="Increase">▲</span>;
  }
  if (direction === "decrease") {
    return <span className="text-red-500 text-xs" aria-label="Decrease">▼</span>;
  }
  return null;
}

// ── Capability chip ───────────────────────────────────────────────────────────

function CapabilityChip({ id }: { id: string }) {
  const labels: Record<string, string> = {
    document_intelligence: "Doc Intelligence",
    sql_execution: "SQL Execution",
    historical_replay: "Historical Replay",
    metric_contracts: "Metric Contracts",
    sql_regression: "SQL Regression",
    reconciliation: "Reconciliation",
    dataset_profiling: "Dataset Profiling",
    dataset_diff: "Dataset Diff",
    join_audit: "Join Audit",
    incident_investigation: "Incident Investigation",
  };
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 dark:border-indigo-700 dark:bg-indigo-900/30 dark:text-indigo-300">
      {labels[id] ?? id}
    </span>
  );
}

// ── Single claim row ──────────────────────────────────────────────────────────

function ClaimRow({ claim }: { claim: ReportedClaim }) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-slate-100 bg-white p-3 shadow-sm dark:border-slate-700 dark:bg-slate-800/60">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="text-[10px] font-mono text-slate-400">{claim.claim_id}</span>
          {claim.metric_name && (
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600 dark:bg-slate-700 dark:text-slate-300">
              {claim.metric_name}
            </span>
          )}
          {claim.numerical_value && (
            <span className="font-semibold text-sm text-slate-900 dark:text-slate-100">
              <DirectionIcon direction={claim.direction} /> {claim.numerical_value}
              {claim.unit === "%" ? "%" : ""}
            </span>
          )}
        </div>
        <div className="flex-shrink-0">
          <ValidationBadge status={claim.validation_status} />
        </div>
      </div>
      <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed line-clamp-3">
        {claim.claim_text}
      </p>
      <div className="flex items-center gap-2 text-[10px] text-slate-400">
        <span>p.{claim.citation.page_number}</span>
        {claim.citation.section_id && (
          <span>· §{claim.citation.section_id}</span>
        )}
        <span>· {claim.citation.extraction_method}</span>
        {claim.comparison_period && (
          <span>· {claim.comparison_period}</span>
        )}
      </div>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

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
    <div className={`flex flex-col gap-4 rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-slate-700 dark:bg-slate-900/50 ${className}`}>
      {/* Header */}
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-lg">📄</span>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100 leading-tight">
              {filename ? filename : "Document Evidence"}
            </h3>
          </div>
          {business_objective && (
            <p className="mt-1 text-xs text-slate-600 dark:text-slate-400 leading-relaxed max-w-prose">
              {business_objective.slice(0, 300)}
            </p>
          )}
        </div>
      </div>

      {/* Parsing warnings */}
      {warnings.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 dark:border-amber-700 dark:bg-amber-900/20">
          <p className="text-xs font-semibold text-amber-800 dark:text-amber-300 mb-1">Parsing Warnings</p>
          <ul className="list-disc list-inside space-y-0.5">
            {warnings.map((w, i) => (
              <li key={i} className="text-xs text-amber-700 dark:text-amber-400">{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Key context chips */}
      {(relevant_metrics.length > 0 || time_periods.length > 0 || currency_and_units.length > 0) && (
        <div className="flex flex-wrap gap-1.5">
          {relevant_metrics.slice(0, 6).map((m) => (
            <span key={m} className="rounded-full bg-blue-100 px-2 py-0.5 text-[11px] font-medium text-blue-700 dark:bg-blue-900/30 dark:text-blue-300">
              {m}
            </span>
          ))}
          {time_periods.slice(0, 4).map((p) => (
            <span key={p} className="rounded-full bg-purple-100 px-2 py-0.5 text-[11px] font-medium text-purple-700 dark:bg-purple-900/30 dark:text-purple-300">
              {p}
            </span>
          ))}
          {currency_and_units.slice(0, 3).map((c) => (
            <span key={c} className="rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-600 dark:bg-slate-700 dark:text-slate-300">
              {c}
            </span>
          ))}
        </div>
      )}

      {/* Primary question */}
      {primary_questions.length > 0 && (
        <div className="rounded-lg border border-indigo-100 bg-indigo-50/60 p-3 dark:border-indigo-800 dark:bg-indigo-900/20">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-indigo-500 dark:text-indigo-400 mb-1">
            Primary Investigation Question
          </p>
          <p className="text-xs text-indigo-800 dark:text-indigo-200 leading-relaxed">
            {primary_questions[0]}
          </p>
        </div>
      )}

      {/* Reported claims */}
      {claimsToShow.length > 0 && (
        <div>
          <div className="flex items-center justify-between mb-2">
            <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">
              Reported Claims
              <span className="ml-1.5 font-normal text-slate-400">
                ({reported_claims.length} extracted · all unverified document evidence)
              </span>
            </p>
          </div>
          <div className="flex flex-col gap-2">
            {claimsToShow.map((c) => (
              <ClaimRow key={c.claim_id} claim={c} />
            ))}
          </div>
          {hiddenCount > 0 && (
            <p className="mt-2 text-xs text-slate-400 text-center">
              +{hiddenCount} more claim{hiddenCount !== 1 ? "s" : ""} not shown
            </p>
          )}
        </div>
      )}

      {/* Recommended capabilities */}
      {potentially_relevant_capabilities.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
            Recommended Capabilities
          </p>
          <div className="flex flex-wrap gap-1.5">
            {potentially_relevant_capabilities.map((cap) => (
              <CapabilityChip key={cap} id={cap} />
            ))}
          </div>
        </div>
      )}

      {/* Missing inputs */}
      {missing_inputs.length > 0 && (
        <div className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-800/60">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 mb-1.5">
            Missing Inputs for Full Verification
          </p>
          <ul className="list-disc list-inside space-y-1">
            {missing_inputs.map((m, i) => (
              <li key={i} className="text-xs text-slate-600 dark:text-slate-400">{m}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Ambiguities */}
      {ambiguities.length > 0 && (
        <div className="rounded-lg border border-orange-100 bg-orange-50/50 p-3 dark:border-orange-800 dark:bg-orange-900/10">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-orange-600 dark:text-orange-400 mb-1">
            Ambiguities
          </p>
          <ul className="list-disc list-inside space-y-0.5">
            {ambiguities.map((a, i) => (
              <li key={i} className="text-xs text-orange-700 dark:text-orange-300">{a}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
