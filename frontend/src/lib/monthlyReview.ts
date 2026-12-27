export type DriveFileChoice = {id:string; name:string; version:string; mimeType:"text/plain"|"application/vnd.google-apps.document"};
export type DriveContext = {source_type:"drive_document";source_id:string;status:"dated_excerpts"|"no_dated_excerpts";eligible_lines:number;omitted_lines:number;excerpts:{month:string;line_number:number;excerpt:string;truncated:boolean}[];provenance:{file_id:string;name:string;mime_type:string;version:string;modified_time:string;content_sha256:string;byte_count:number;retrieved_at:string};interpretation:string};
export function normalizeDriveChoices(items: unknown): DriveFileChoice[] {
  if(!Array.isArray(items)) return [];
  const choices: DriveFileChoice[]=[];
  const bounded=items.slice(0,5),ids=new Map<string,number>();
  for(const value of bounded)if(object(value)&&typeof value.id==="string")ids.set(value.id,(ids.get(value.id)??0)+1);
  for(const value of bounded) {
    if(!object(value)||typeof value.id!=="string"||!/^[A-Za-z0-9_-]{1,200}$/.test(value.id)) continue;
    if(typeof value.name!=="string"||value.name.length<1||value.name.length>255||/[\x00-\x1f]/.test(value.name)||typeof value.version!=="string"||!/^\d{1,24}$/.test(value.version)||!object(value.capabilities)||value.capabilities.canDownload!==true) continue;
    if(value.mimeType!=="text/plain"&&value.mimeType!=="application/vnd.google-apps.document") continue;
    if(value.mimeType==="text/plain"&&(typeof value.size!=="string"||!/^\d{1,18}$/.test(value.size)||Number(value.size)>65536)) continue;
    if(ids.get(value.id)!==1) continue;
    choices.push({id:value.id,name:value.name,version:value.version,mimeType:value.mimeType});
  }
  return choices;
}
export type AggregationMode = "monthly"|"sum"|"count";
export type TransactionMonthReceipt = {month:string;source_rows:number;null_measure_rows:number|null;actual_withheld:boolean;aggregate_row:number};
export type TransactionReceipt = {aggregation:"sum"|"count";calendar_timezone:"UTC";time_field_type:string;source_rows:number;monthly_row_counts:TransactionMonthReceipt[];row_limit:number;start_month:string;end_month:string;row_reference:string;range_policy:string;null_timestamp_policy:string;duplicate_policy:string;null_measure_policy:string};
export function eligibleReviewPeriod(type:string,mode:AggregationMode):boolean {
 return (mode==="monthly"?/^(?:date|text|string|varchar|character varying|character|char)(?:\s*\(\d+\))?$/i:/^(?:date|timestamptz(?:\s*\(\d+\))?|timestamp(?:\s*\(\d+\))?(?: with(?:out)? time zone)?)$/i).test(type.trim());
}
export function eligibleReviewMeasure(type:string,mode:AggregationMode):boolean {
 return mode!=="count"&&(mode==="monthly"?/^(?:smallint|integer|bigint|int|numeric|decimal|real|double precision|float|serial|smallserial|bigserial)(?:\s*\(\d+(?:\s*,\s*\d+)?\))?$/i:/^(?:smallint|integer|bigint|int|numeric|decimal|serial|smallserial|bigserial)(?:\s*\(\d+(?:\s*,\s*\d+)?\))?$/i).test(type.trim());
}
export function transactionReviewFields(mode:AggregationMode,confirmed:boolean):Record<string,string>|null {
 return mode==="monthly"?{}:confirmed?{aggregation:mode,calendar_timezone:"UTC",confirm_transaction_rows:"true"}:null;
}
export function validReviewRange(start:string,end:string,mode:AggregationMode):boolean {
 return month(start)&&month(end)&&monthIndex(end)>=monthIndex(start)&&monthIndex(end)-monthIndex(start)<120&&(mode==="monthly"||end!=="9999-12");
}
export type Month = {month: string; actual: number | null; target: number | null; actual_minus_target: number | null; mom_change: number | null; mom_change_pct: number | null; trailing_3mo_mean: number | null; evidence: {actual_row: number | null; target_row: number | null}};
export type Review = {status: "ready" | "insufficient_overlap"; artifact: {kind: "monthly_business_review"; data: {months: Month[]; coverage: {expected_months: number; actual_observed_months: number; target_observed_months: number; comparable_months: number}; summary: {latest_actual_month: string | null; latest_actual: number | null; largest_absolute_target_gap_month: string | null; largest_absolute_target_gap_signed: number | null}; interpretation: string[]}}; source_evidence: {metric_name: string; unit: string; actual: {connection_id: string; schema: string; table: string; month_column: string; actual_column: string; query_template: string; snapshot: string} & Partial<TransactionReceipt>; target: {filename: string; sha256: string; input_rows: number; month_column: string; target_column: string}; drive_context?:DriveContext}; limitations: string[]};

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

type Expected = {connectionId:string; table:string; monthColumn:string; actualColumn:string; csvMonth:string; csvTarget:string; start:string; end:string; metric:string; unit:string; filename:string; drive?:DriveFileChoice; aggregation?:AggregationMode};
function object(value: unknown): value is Record<string, unknown> {return typeof value === "object" && value!==null && !Array.isArray(value);}
function nullableNumber(value:unknown): value is number|null {return value===null || typeof value==="number" && Number.isFinite(value);}
function nullableRow(value:unknown) {return value===null || typeof value==="number" && Number.isInteger(value) && value>=1 && value<=120;}
function month(value:unknown): value is string {return typeof value==="string" && /^[0-9]{4}-(0[1-9]|1[0-2])$/.test(value) && !value.startsWith("0000");}
function monthIndex(value:string) {return Number(value.slice(0,4))*12+Number(value.slice(5));}
function strings(value:unknown): value is string[] {return Array.isArray(value) && value.length<=30 && value.every(item=>typeof item==="string" && item.length<=2048);}
function count(value:unknown): value is number {return typeof value==="number" && Number.isInteger(value) && value>=0 && value<=120;}

function validDriveContext(value:unknown, expected:Expected): boolean {
  if(!expected.drive) return value===undefined;
  const selected=expected.drive;
  if(!object(value)||value.source_type!=="drive_document"||value.source_id!==`gdrive:${selected.id}`||!object(value.provenance)||typeof value.interpretation!=="string"||value.interpretation.length>500) return false;
  const p=value.provenance;
  if(p.file_id!==selected.id||p.name!==selected.name||p.version!==selected.version||p.mime_type!==selected.mimeType||typeof p.content_sha256!=="string"||!/^[0-9a-f]{64}$/.test(p.content_sha256)||typeof p.byte_count!=="number"||!Number.isInteger(p.byte_count)||p.byte_count<1||p.byte_count>65536||![p.modified_time,p.retrieved_at].every(v=>typeof v==="string"&&v.length>0&&v.length<=64)) return false;
  if(!Array.isArray(value.excerpts)||value.excerpts.length>12||typeof value.eligible_lines!=="number"||!Number.isInteger(value.eligible_lines)||value.eligible_lines<value.excerpts.length||value.eligible_lines>24000||value.omitted_lines!==value.eligible_lines-value.excerpts.length||(value.status!=="dated_excerpts"&&value.status!=="no_dated_excerpts")||(value.status==="dated_excerpts")!==(value.excerpts.length>0)) return false;
  const lines=new Set<number>(), perMonth=new Map<string,number>();
  for(const e of value.excerpts){
    if(!object(e)||!month(e.month)||e.month<expected.start||e.month>expected.end||typeof e.line_number!=="number"||!Number.isInteger(e.line_number)||e.line_number<1||e.line_number>24000||lines.has(e.line_number)||typeof e.excerpt!=="string"||e.excerpt.length<1||e.excerpt.length>280||typeof e.truncated!=="boolean"||!e.excerpt.startsWith(e.month)) return false;
    lines.add(e.line_number); const count=(perMonth.get(e.month)??0)+1;if(count>3)return false;perMonth.set(e.month,count);
  }
  return true;
}

function validTransactionReceipt(actual:Record<string,unknown>,months:unknown[],expected:Expected):boolean {
 const mode=expected.aggregation??"monthly";
 if(mode==="monthly")return actual.aggregation===undefined&&actual.monthly_row_counts===undefined&&actual.calendar_timezone===undefined;
 if(actual.aggregation!==mode||actual.calendar_timezone!=="UTC"||actual.start_month!==expected.start||actual.end_month!==expected.end||actual.row_limit!==10000||typeof actual.time_field_type!=="string"||!eligibleReviewPeriod(actual.time_field_type,mode))return false;
 if(![actual.row_reference,actual.range_policy,actual.null_timestamp_policy,actual.duplicate_policy,actual.null_measure_policy].every(v=>typeof v==="string"&&v.length>0&&v.length<=500))return false;
 const sourceRows=actual.source_rows,records=actual.monthly_row_counts;
 if(typeof sourceRows!=="number"||!Number.isInteger(sourceRows)||sourceRows<0||sourceRows>10000||!Array.isArray(records)||records.length>120)return false;
 let total=0,previous="";const byMonth=new Map<string,Record<string,unknown>>();
 for(const [i,r] of records.entries()){
  if(!object(r)||!month(r.month)||r.month<expected.start||r.month>expected.end||r.month<=previous||r.aggregate_row!==i+1||typeof r.source_rows!=="number"||!Number.isInteger(r.source_rows)||r.source_rows<1||r.source_rows>10000||typeof r.actual_withheld!=="boolean")return false;
  if(mode==="count"?r.null_measure_rows!==null||r.actual_withheld:typeof r.null_measure_rows!=="number"||!Number.isInteger(r.null_measure_rows)||r.null_measure_rows<0||r.null_measure_rows>r.source_rows||r.actual_withheld!==(r.null_measure_rows>0))return false;
  previous=r.month;byMonth.set(r.month,r);total+=r.source_rows;
 }
 if(total!==sourceRows)return false;
 for(const r of months){if(!object(r)||!month(r.month)||!object(r.evidence))return false;const receipt=byMonth.get(r.month);if(!receipt){if(r.actual!==null||r.evidence.actual_row!==null)return false;continue;}if(r.evidence.actual_row!==receipt.aggregate_row)return false;if(mode==="count"?r.actual!==receipt.source_rows:receipt.actual_withheld?r.actual!==null:r.actual===null)return false;}
 return true;
}

/** Validate the entire portion of the server payload that this desk renders. */
export function isMonthlyReviewResponse(value: unknown, expected:Expected): value is Review {
  if (!object(value) || !["ready","insufficient_overlap"].includes(String(value.status)) || !strings(value.limitations)) return false;
  const artifact=value.artifact, source=value.source_evidence;
  if (!object(artifact) || artifact.kind!=="monthly_business_review" || !object(artifact.data) || !object(source)) return false;
  const {months,coverage,summary,interpretation}=artifact.data;
  const {actual,target}=source;
  if (!object(actual) || !object(target) || source.metric_name!==expected.metric.trim() || source.unit!==expected.unit.trim() || !validDriveContext(source.drive_context,expected)) return false;
  if(actual.connection_id!==expected.connectionId || actual.schema!=="public" || actual.table!==expected.table || actual.month_column!==expected.monthColumn || actual.actual_column!==expected.actualColumn || typeof actual.query_template!=="string" || typeof actual.snapshot!=="string") return false;
  if(target.filename!==expected.filename || target.month_column!==expected.csvMonth || target.target_column!==expected.csvTarget || typeof target.sha256!=="string" || !/^[0-9a-f]{64}$/.test(target.sha256) || !count(target.input_rows)) return false;
  if (!Array.isArray(months) || months.length<1 || months.length>120 || !object(coverage) || !object(summary) || !strings(interpretation)) return false;
  if (!month(expected.start) || !month(expected.end) || monthIndex(expected.end)-monthIndex(expected.start)+1!==months.length) return false;
  for(const [index,row] of months.entries()) {
    if(!object(row) || !month(row.month) || monthIndex(row.month)!==monthIndex(expected.start)+index || !object(row.evidence)) return false;
    if(![row.actual,row.target,row.actual_minus_target,row.mom_change,row.mom_change_pct,row.trailing_3mo_mean].every(nullableNumber) || !nullableRow(row.evidence.actual_row) || !nullableRow(row.evidence.target_row)) return false;
    if((row.actual!==null && Math.abs(row.actual as number)>1e12) || (row.target!==null && Math.abs(row.target as number)>1e12)) return false;
  }
  if(!validTransactionReceipt(actual,months,expected))return false;
  for(const key of ["expected_months","actual_observed_months","target_observed_months","comparable_months"] as const) if(!count(coverage[key]) || Number(coverage[key])>months.length) return false;
  if(coverage.expected_months!==months.length || coverage.actual_observed_months!==months.filter(row=>row.actual!==null).length || coverage.target_observed_months!==months.filter(row=>row.target!==null).length || coverage.comparable_months!==months.filter(row=>row.actual!==null && row.target!==null).length || (value.status==="ready")!==(Number(coverage.comparable_months)>0)) return false;
  if(!nullableNumber(summary.latest_actual) || !nullableNumber(summary.largest_absolute_target_gap_signed) || !(summary.latest_actual_month===null || month(summary.latest_actual_month)) || !(summary.largest_absolute_target_gap_month===null || month(summary.largest_absolute_target_gap_month))) return false;
  const latest=months.find(row=>row.month===summary.latest_actual_month), largest=months.find(row=>row.month===summary.largest_absolute_target_gap_month);
  if((latest?.actual??null)!==summary.latest_actual || (largest?.actual_minus_target??null)!==summary.largest_absolute_target_gap_signed) return false;
  return true;
}
