/** Standalone UI contract draft. Server authorization and manifest verification remain required. */
export type Scope = {schema: string; table: string; grain: string; report_start: string; report_end: string};
export type Template = {aggregate: "count" | "sum"; column: string | null; filter_column: string | null; filter_value: string | null};
export type Capture = {id: string; sourceId: string; name: string; contentHash: string; ready: boolean; sourceType: "postgresql"; tables: {schema: string; table: string; columns: {name: string; type: string}[]}[]};
export type Existing = {metricName: string; sourceId: string; referenceVersionId: string; referenceHash: string; expectedVersion: number; scope: Scope; unit: string; currency: string | null; template: Template};
export type AuthoringContext = {workspaceId: string; role: "owner" | "unavailable"; captures: Capture[]; existing?: Existing};
export type AuthoringFields = {metricName: string; captureId: string; schema: string; table: string; grain: string; reportStart: string; reportEnd: string; aggregate: "count" | "sum"; column: string; filterColumn: string; filterValue: string; unit: string; currency: string; attested: boolean};
export type AuthorCommand = {workspace_id: string; source_id: string; reference_version_id: string; request_id: string; metric_name: string; expected_version: number; scope: Scope; template: Template; unit: string; currency: string | null; attest_existing_baseline: boolean};
export type Validation = {ok: true; command: AuthorCommand; referenceHash: string} | {ok: false; errors: string[]};

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const SHA = /^[0-9a-f]{64}$/;
const IDENT = /^[A-Za-z_][A-Za-z0-9_]{0,62}$/;
export const numericTypes = new Set(["smallint", "integer", "bigint", "numeric", "decimal"]);
export const textTypes = new Set(["text", "character", "character varying"]);
const date = (v: string) => /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(Date.parse(v)) && new Date(Date.parse(v)).toISOString().slice(0, 10) === v && !v.startsWith("0000-");

export function eligibleCaptures(context: AuthoringContext): Capture[] {
  return context.role === "owner" ? context.captures.filter(c =>
    c.ready && c.sourceType === "postgresql" && ID.test(c.id) && ID.test(c.sourceId) && SHA.test(c.contentHash) &&
    (!context.existing || (c.id === context.existing.referenceVersionId && c.sourceId === context.existing.sourceId && c.contentHash === context.existing.referenceHash))
  ) : [];
}
export function eligibleTables(capture?: Capture): Capture["tables"] {
  if (!capture) return [];
  return capture.tables.filter(t => IDENT.test(t.schema) && IDENT.test(t.table) &&
    capture.tables.filter(other => other.table.toLowerCase() === t.table.toLowerCase()).length === 1 &&
    t.columns.every(c => typeof c.name === "string") &&
    new Set(t.columns.map(c => c.name.toLowerCase())).size === t.columns.length);
}
export function initialFields(context: AuthoringContext): AuthoringFields {
  const e = context.existing;
  return {
    metricName: e?.metricName ?? "", captureId: e?.referenceVersionId ?? "", schema: e?.scope.schema ?? "",
    table: e?.scope.table ?? "", grain: e?.scope.grain ?? "", reportStart: e?.scope.report_start ?? "",
    reportEnd: e?.scope.report_end ?? "", aggregate: e?.template.aggregate ?? "count", column: e?.template.column ?? "",
    filterColumn: e?.template.filter_column ?? "", filterValue: e?.template.filter_value ?? "",
    unit: e?.unit ?? "", currency: e?.currency ?? "", attested: false
  };
}

export function validateAuthoring(context: AuthoringContext, fields: AuthoringFields, requestId: string): Validation {
  const errors: string[] = [];
  const e = context.existing;
  if (context.role !== "owner" || !ID.test(context.workspaceId)) errors.push("A verified owner workspace is required.");
  if (!ID.test(requestId)) errors.push("A valid request identity is required.");
  if (!fields.metricName.trim() || fields.metricName.trim() !== fields.metricName || fields.metricName.length > 255) errors.push("Enter a metric name without surrounding whitespace.");
  const captures = eligibleCaptures(context).filter(c => c.id === fields.captureId);
  const capture = captures.length === 1 ? captures[0] : undefined;
  if (!capture) errors.push("Choose one authorized ready capture.");
  const table = eligibleTables(capture).find(t => t.schema === fields.schema && t.table === fields.table);
  if (!table) errors.push("Choose one unambiguous captured table.");
  if (!fields.grain.trim() || fields.grain.length > 160) errors.push("Describe the reporting grain (up to 160 characters).");
  if (!date(fields.reportStart) || !date(fields.reportEnd) || fields.reportStart > fields.reportEnd) errors.push("Enter a valid reporting interval.");
  const scope: Scope = {schema: fields.schema, table: fields.table, grain: fields.grain, report_start: fields.reportStart, report_end: fields.reportEnd};
  const column = (name: string, allowed: Set<string>) => IDENT.test(name) && !!table?.columns.some(c => c.name === name && allowed.has(c.type));
  if (fields.aggregate !== "count" && fields.aggregate !== "sum") errors.push("Choose count or sum.");
  if (fields.aggregate === "sum" && !column(fields.column, numericTypes)) errors.push("Choose an exact numeric column to sum.");
  if (fields.aggregate === "count" && fields.column) errors.push("Count does not take a column.");
  if (fields.filterColumn || fields.filterValue) {
    if (!column(fields.filterColumn, textTypes)) errors.push("Choose a supported text filter column.");
    if (!fields.filterValue || fields.filterValue.length > 120 || /[;\u0000-\u001f]/.test(fields.filterValue)) errors.push("Enter a bounded, nonempty text filter value.");
  }
  const unit = fields.aggregate === "count" ? "count" : fields.unit;
  const currency = fields.aggregate === "count" ? null : fields.currency || null;
  if (fields.aggregate === "sum" && (!unit || unit === "count" || unit.trim() !== unit || unit.length > 64)) errors.push("Enter the exact unit for this sum.");
  if (currency !== null && (!/^[A-Z]{3}$/.test(currency) || unit !== currency)) errors.push("Currency must be a three-letter code matching the unit.");
  const template: Template = {aggregate: fields.aggregate, column: fields.aggregate === "sum" ? fields.column : null, filter_column: fields.filterColumn || null, filter_value: fields.filterValue || null};
  if (e) {
    if (!Number.isInteger(e.expectedVersion) || e.expectedVersion < 1) errors.push("The exact latest version is unavailable.");
    if (fields.metricName !== e.metricName || fields.captureId !== e.referenceVersionId || Object.keys(scope).some(k => scope[k as keyof Scope] !== e.scope[k as keyof Scope]) || unit !== e.unit || currency !== e.currency) errors.push("Candidate versions must retain the original metric, reference, grain, interval and unit.");
    if (Object.keys(template).every(k => template[k as keyof Template] === e.template[k as keyof Template])) errors.push("Change the metric rule before appending a candidate.");
    if (fields.attested) errors.push("Baseline attestation does not apply to a candidate.");
  } else if (!fields.attested) errors.push("Confirm that version one records the previously reported rule.");
  if (errors.length || !capture) return {ok: false, errors};
  return {ok: true, referenceHash: capture.contentHash, command: {
    workspace_id: context.workspaceId, source_id: capture.sourceId, reference_version_id: capture.id, request_id: requestId,
    metric_name: fields.metricName, expected_version: e?.expectedVersion ?? 0, scope, template, unit, currency,
    attest_existing_baseline: !e && fields.attested
  }};
}

export function sameReview(a: Extract<Validation, {ok: true}>, b: Validation): boolean {
  return b.ok && a.referenceHash === b.referenceHash && JSON.stringify(a.command) === JSON.stringify(b.command);
}
