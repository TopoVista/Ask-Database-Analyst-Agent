export type EvidenceStatus = "strong" | "partial" | "weak" | "none";
export type ClaimStatus = "verified" | "refuted" | "unverifiable" | "partial";

export interface Claim {
  text: string;
  status: ClaimStatus;
  evidence?: string;
}
export interface InvestigationReportData {
  executive_summary?: string;
  evidence_status?: EvidenceStatus;
  claims: Claim[];
  arithmetic_checks: Array<{ label: string; result: string; status: "consistent" | "computed" | "warning" | "unverified" | "pass" | "fail" }>;
  limitations: string[];
  recommendations: string[];
}
const record = (v: unknown): Record<string, unknown> =>
  v !== null && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : {};
const str = (v: unknown): string => typeof v === "string" ? v.trim() : "";
const strings = (v: unknown): string[] => Array.isArray(v) ? v.map(str).filter(Boolean) : [];
const unique = (a: string[]) => Array.from(new Set(a));

export function normalizeInvestigationReport(input: unknown): InvestigationReportData {
  const r = record(input);
  const summary = record(r.executive_summary);
  const rawStatus = str(summary.evidence_status) || str(r.evidence_status);
  const evidenceStatus: EvidenceStatus | undefined =
    rawStatus === "verified" || rawStatus === "strong" ? "strong" :
    rawStatus === "partially_verified" || rawStatus === "partial" ? "partial" :
    rawStatus === "weak" ? "weak" :
    rawStatus === "document_only_unverified" || rawStatus === "none" ? "none" : undefined;
  const findings = strings(summary.key_findings);
  const claims: Claim[] = (Array.isArray(r.claims) ? r.claims : []).flatMap(item => {
    const claim = record(item);
    const text = str(claim.claim_text) || str(claim.text);
    if (!text) return [];
    const raw = str(claim.validation_status) || str(claim.status);
    const status: ClaimStatus = raw === "verified" ? "verified" :
      raw === "contradicted" || raw === "refuted" ? "refuted" :
      raw === "partial" ? "partial" : "unverifiable";
    const citation = record(claim.citation);
    const page = Number.isInteger(citation.page_number) && Number(citation.page_number) > 0
      ? `Page ${citation.page_number}` : "";
    const evidence = [str(claim.verification_note) || str(claim.evidence), page, str(citation.excerpt)].filter(Boolean).join(" · ");
    return [{ text, status, ...(evidence ? { evidence } : {}) }];
  });
  const checks: InvestigationReportData["arithmetic_checks"] = (Array.isArray(r.arithmetic_checks) ? r.arithmetic_checks : []).flatMap(item => {
    const check = record(item);
    const label = str(check.title) || str(check.label);
    const result = str(check.detail) || str(check.result);
    if (!label || !result) return [];
    const raw = str(check.status);
    const status: InvestigationReportData["arithmetic_checks"][number]["status"] =
      raw === "consistent" || raw === "computed" || raw === "warning" || raw === "unverified" || raw === "pass" || raw === "fail" ? raw :
      check.passed === true ? "pass" : check.passed === false ? "fail" : "unverified";
    return [{ label, result, status }];
  });
  return {
    executive_summary: str(r.executive_summary) || [str(summary.objective), ...findings].filter(Boolean).join("\n\n") || undefined,
    evidence_status: evidenceStatus,
    claims,
    arithmetic_checks: checks,
    limitations: unique([...strings(summary.limitations), ...strings(r.limitations)]),
    recommendations: strings(r.recommendations),
  };
}
