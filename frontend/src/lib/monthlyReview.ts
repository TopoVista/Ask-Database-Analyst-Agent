export type Month = {month: string; actual: number | null; target: number | null; actual_minus_target: number | null; mom_change: number | null; mom_change_pct: number | null; trailing_3mo_mean: number | null; evidence: {actual_row: number | null; target_row: number | null}};
export type Review = {status: "ready" | "insufficient_overlap"; artifact: {kind: "monthly_business_review"; data: {months: Month[]; coverage: {expected_months: number; actual_observed_months: number; target_observed_months: number; comparable_months: number}; summary: {latest_actual_month: string | null; latest_actual: number | null; largest_absolute_target_gap_month: string | null; largest_absolute_target_gap_signed: number | null}; interpretation: string[]}}; source_evidence: {metric_name: string; unit: string; actual: {connection_id: string; schema: string; table: string; month_column: string; actual_column: string; query_template: string; snapshot: string}; target: {filename: string; sha256: string; input_rows: number; month_column: string; target_column: string}}; limitations: string[]};

const identifier = /^[A-Za-z_][A-Za-z0-9_]{0,62}$/;
export function normalizePublicTable(name: string): string | null {
  const bare = name.startsWith("public.") ? name.slice(7) : name;
  return identifier.test(bare) ? bare : null;
}

export function uniquePublicTableKeys(keys: string[]): string[] {
  const counts = new Map<string, number>();
  for (const key of keys) { const normalized=normalizePublicTable(key); if(normalized) counts.set(normalized,(counts.get(normalized)??0)+1); }
  return keys.filter(key=>{ const normalized=normalizePublicTable(key); return normalized!==null && counts.get(normalized)===1; });
}

type Expected = {connectionId:string; table:string; monthColumn:string; actualColumn:string; csvMonth:string; csvTarget:string; start:string; end:string; metric:string; unit:string; filename:string};
function object(value: unknown): value is Record<string, unknown> {return typeof value === "object" && value!==null && !Array.isArray(value);}
function nullableNumber(value:unknown): value is number|null {return value===null || typeof value==="number" && Number.isFinite(value);}
function nullableRow(value:unknown) {return value===null || typeof value==="number" && Number.isInteger(value) && value>=1 && value<=120;}
function month(value:unknown): value is string {return typeof value==="string" && /^[0-9]{4}-(0[1-9]|1[0-2])$/.test(value) && !value.startsWith("0000");}
function monthIndex(value:string) {return Number(value.slice(0,4))*12+Number(value.slice(5));}
function strings(value:unknown): value is string[] {return Array.isArray(value) && value.length<=30 && value.every(item=>typeof item==="string" && item.length<=2048);}
function count(value:unknown): value is number {return typeof value==="number" && Number.isInteger(value) && value>=0 && value<=120;}

/** Validate the entire portion of the server payload that this desk renders. */
export function isMonthlyReviewResponse(value: unknown, expected:Expected): value is Review {
  if (!object(value) || !["ready","insufficient_overlap"].includes(String(value.status)) || !strings(value.limitations)) return false;
  const artifact=value.artifact, source=value.source_evidence;
  if (!object(artifact) || artifact.kind!=="monthly_business_review" || !object(artifact.data) || !object(source)) return false;
  const {months,coverage,summary,interpretation}=artifact.data;
  const {actual,target}=source;
  if (!object(actual) || !object(target) || source.metric_name!==expected.metric.trim() || source.unit!==expected.unit.trim()) return false;
  if(actual.connection_id!==expected.connectionId || actual.schema!=="public" || actual.table!==expected.table || actual.month_column!==expected.monthColumn || actual.actual_column!==expected.actualColumn || typeof actual.query_template!=="string" || typeof actual.snapshot!=="string") return false;
  if(target.filename!==expected.filename || target.month_column!==expected.csvMonth || target.target_column!==expected.csvTarget || typeof target.sha256!=="string" || !/^[0-9a-f]{64}$/.test(target.sha256) || !count(target.input_rows)) return false;
  if (!Array.isArray(months) || months.length<1 || months.length>120 || !object(coverage) || !object(summary) || !strings(interpretation)) return false;
  if (!month(expected.start) || !month(expected.end) || monthIndex(expected.end)-monthIndex(expected.start)+1!==months.length) return false;
  for(const [index,row] of months.entries()) {
    if(!object(row) || !month(row.month) || monthIndex(row.month)!==monthIndex(expected.start)+index || !object(row.evidence)) return false;
    if(![row.actual,row.target,row.actual_minus_target,row.mom_change,row.mom_change_pct,row.trailing_3mo_mean].every(nullableNumber) || !nullableRow(row.evidence.actual_row) || !nullableRow(row.evidence.target_row)) return false;
    if((row.actual!==null && Math.abs(row.actual as number)>1e12) || (row.target!==null && Math.abs(row.target as number)>1e12)) return false;
  }
  for(const key of ["expected_months","actual_observed_months","target_observed_months","comparable_months"] as const) if(!count(coverage[key]) || Number(coverage[key])>months.length) return false;
  if(coverage.expected_months!==months.length || coverage.actual_observed_months!==months.filter(row=>row.actual!==null).length || coverage.target_observed_months!==months.filter(row=>row.target!==null).length || coverage.comparable_months!==months.filter(row=>row.actual!==null && row.target!==null).length || (value.status==="ready")!==(Number(coverage.comparable_months)>0)) return false;
  if(!nullableNumber(summary.latest_actual) || !nullableNumber(summary.largest_absolute_target_gap_signed) || !(summary.latest_actual_month===null || month(summary.latest_actual_month)) || !(summary.largest_absolute_target_gap_month===null || month(summary.largest_absolute_target_gap_month))) return false;
  const latest=months.find(row=>row.month===summary.latest_actual_month), largest=months.find(row=>row.month===summary.largest_absolute_target_gap_month);
  if((latest?.actual??null)!==summary.latest_actual || (largest?.actual_minus_target??null)!==summary.largest_absolute_target_gap_signed) return false;
  return true;
}
