import { API_URL } from "@/lib/constants";
import { readWorkspaceJson } from "@/lib/workspaceRead.mjs";
import { parseApiErrorResponse } from "@/lib/errors";
import type { ConnectionCreate, ConnectionRead, QueryHistoryRead, SessionRead, SchemaResponse, ChatProjectRead, SessionResumePage } from "@/types/api";

async function readJsonResponse<T>(response: Response): Promise<T> {
  const text = await response.text();
  if (!text.trim()) {
    throw new Error("Server returned an empty response.");
  }

  try {
    return JSON.parse(text) as T;
  } catch {
    throw new Error("Invalid response from server.");
  }
}

async function apiFetch<T>(path: string, token?: string | null, init: RequestInit = {}): Promise<T> {
  try {
    const url = `${API_URL}${path}`;
    const headers = new Headers(init.headers);

    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    const shouldSendJsonContentType = init.body !== undefined && !(init.body instanceof FormData) && !headers.has("Content-Type");
    if (shouldSendJsonContentType) {
      headers.set("Content-Type", "application/json");
    }

    const response = await fetch(url, {
      ...init,
      headers,
      cache: "no-store",
    });

    if (!response.ok) {
      const text = await response.text();
      try {
        const parsed = JSON.parse(text);
        const message =
          typeof parsed?.detail === "string"
            ? parsed.detail
            : typeof parsed?.message === "string"
              ? parsed.message
              : text;
        throw new Error(message || `Request failed: ${response.status}`);
      } catch {
        throw new Error(text || `Request failed: ${response.status}`);
      }
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return await readJsonResponse<T>(response);
  } catch (error) {
    throw error;
  }
}

export async function createConnection(payload: ConnectionCreate, token?: string | null) {
  return apiFetch<ConnectionRead>("/api/v1/connections", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function testConnection(connectionId: string, token?: string | null) {
  return apiFetch<{ success: boolean; message: string }>(`/api/v1/connections/${connectionId}/test`, token, {
    method: "POST",
  });
}

export async function deleteConnection(connectionId: string, token?: string | null) {
  return apiFetch<void>(`/api/v1/connections/${connectionId}`, token, {
    method: "DELETE",
  });
}

export async function getSchema(connectionId: string, token?: string | null) {
  return apiFetch<SchemaResponse>(`/api/v1/schema/${connectionId}`, token);
}

export async function listConnections(token?: string | null) {
  return readWorkspaceJson<ConnectionRead[]>(API_URL + "/api/v1/connections", token, {accept:Array.isArray});
}

export async function listSessions(token?: string | null, projectId?: string | null) {
  const query = projectId ? "?project_id=" + encodeURIComponent(projectId) : "";
  return apiFetch<SessionRead[]>("/api/v1/sessions" + query, token);
}

export function listChatProjects(token?: string | null) {
  return apiFetch<ChatProjectRead[]>("/api/v1/sessions/projects", token);
}

export function createChatProject(payload: { id: string; connection_id: string; name: string }, token?: string | null) {
  return apiFetch<ChatProjectRead>("/api/v1/sessions/projects", token, { method: "POST", body: JSON.stringify(payload) });
}

export function createProjectSession(projectId: string, payload: { id: string; title: string }, token?: string | null) {
  return apiFetch<SessionRead>("/api/v1/sessions/projects/" + encodeURIComponent(projectId) + "/sessions", token, { method: "POST", body: JSON.stringify(payload) });
}

export function resumeQuerySession(sessionId: string, before: string | null, token?: string | null) {
  const query = new URLSearchParams({ limit: "50" });
  if (before) query.set("before", before);
  return apiFetch<SessionResumePage>("/api/v1/sessions/" + encodeURIComponent(sessionId) + "/resume?" + query.toString(), token);
}

export async function getSession(sessionId: string, token?: string | null) {
  return apiFetch<{ session: SessionRead; history: QueryHistoryRead[] }>(`/api/v1/sessions/${sessionId}`, token);
}

// --- Specialists ---

export interface SpecialistInfo {
  id: string;
  name: string;
  description: string;
  capabilities: string[];
  supported_data_types: string[];
  tools: string[];
  available: boolean;
  direct_invocation: boolean;
  execution_preference?: "isolated_worker" | "local" | "pipeline";
  skills: string[];
  skill_inputs?: Record<string, SpecialistInput[]>;
}

export interface SpecialistInput {
  name: string;
  kind: "text" | "number" | "boolean" | "list" | "rows" | "object";
  required: boolean;
  default: unknown;
}

export async function listSpecialists(token?: string | null) {
  return apiFetch<{ specialists: SpecialistInfo[]; count: number }>("/api/v1/specialists", token);
}

// --- Evaluation ---

export interface AuditFinding {
  severity: string;
  category: string;
  message: string;
  details: string;
}

export interface SecurityAuditResult {
  passed: boolean;
  findings: AuditFinding[];
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
}

export async function runSecurityAudit(token?: string | null) {
  return apiFetch<SecurityAuditResult>("/api/v1/evaluation/security-audit", token);
}

// --- Datasets ---

export interface DatasetRead {
  id: string;
  name: string;
  filename: string;
  source_type: string;
  row_count: number | null;
  column_count: number | null;
  created_at: string;
  storage_status?: string | null;
  storage_warning?: string | null;
  descriptor: Record<string, unknown> | null;
}

export interface DatasetListResponse {
  datasets: DatasetRead[];
  total: number;
}

export interface TablePreviewResponse {
  dataset_id: string;
  table_name: string;
  columns: string[];
  rows_preview: Record<string, unknown>[];
}

export interface DatasetAnalysisResponse {
  dataset_id: string;
  dataset_name: string;
  operation: "schema_summary" | "group_count" | "group_sum";
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  evidence: Record<string, unknown>;
}

export async function listDatasets(token?: string | null) {
  return apiFetch<DatasetListResponse>("/api/v1/datasets", token);
}

export async function uploadDataset(file: File, token?: string | null) {
  const formData = new FormData();
  formData.append("file", file);
  return apiFetch<DatasetRead>("/api/v1/datasets", token, {
    method: "POST",
    body: formData,
  });
}

export async function getDataset(datasetId: string, token?: string | null) {
  return apiFetch<DatasetRead>(`/api/v1/datasets/${datasetId}`, token);
}

export async function profileDataset(datasetId: string, token?: string | null) {
  return apiFetch<DatasetRead>(`/api/v1/datasets/${datasetId}/profile`, token, {
    method: "POST",
  });
}

export async function previewDataset(datasetId: string, token?: string | null, limit = 20) {
  return apiFetch<TablePreviewResponse>(
    `/api/v1/datasets/${datasetId}/preview?limit=${limit}`,
    token
  );
}

export async function analyzeDataset(
  datasetId: string,
  body: { operation: "schema_summary" | "group_count" | "group_sum"; group_by?: string; measure?: string },
  token?: string | null,
) {
  return apiFetch<DatasetAnalysisResponse>(`/api/v1/datasets/${datasetId}/analysis`, token, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function deleteDataset(datasetId: string, token?: string | null) {
  return apiFetch<void>(`/api/v1/datasets/${datasetId}`, token, {
    method: "DELETE",
  });
}

// --- Simulation ---

export interface SimulationRequest {
  question: string;
  parameters: Record<string, string | number | boolean>;
}

// --- Specialists ---

export async function invokeSpecialist(
  specialistId: string,
  skill: string,
  params: Record<string, unknown>,
  token?: string | null
) {
  return apiFetch<{ specialist_id: string; skill: string; result: unknown; execution_mode?: "isolated_worker" | "local" | "local_fallback" }>(
    `/api/v1/specialists/${specialistId}/invoke`,
    token,
    {
      method: "POST",
      body: JSON.stringify({ skill, params }),
    }
  );
}

// --- Evaluation Benchmarks ---

export interface BenchmarkResult {
  benchmark_id: string;
  mode?: string;
  total_cases: number;
  passed: number;
  failed: number;
  accuracy: number;
  total_time_ms: number;
  cases: Record<string, unknown>[];
}

export async function runNLQBenchmark(token?: string | null) {
  return apiFetch<BenchmarkResult>("/api/v1/evaluation/benchmarks/nlq_to_sql/run", token, {
    method: "POST",
  });
}

export async function runEDABenchmark(token?: string | null) {
  return apiFetch<BenchmarkResult>("/api/v1/evaluation/benchmarks/eda_correctness/run", token, {
    method: "POST",
  });
}

export async function runNLPBenchmark(token?: string | null) {
  return apiFetch<BenchmarkResult>("/api/v1/evaluation/benchmarks/nlp_sentiment/run", token, {
    method: "POST",
  });
}

export interface MetricTraceReplayCell {
  label: string;
  result_inr: string | null;
  status: "completed" | "failed" | "running";
  error: string | null;
}

export interface MetricTraceDemoResult {
  workspace_id: string;
  replay_id: string;
  status: string;
  headline: string;
  inputs: Record<string, string>;
  cells: MetricTraceReplayCell[];
  attribution: {
    data_effect: string;
    definition_effect: string;
    interaction_effect: string;
    data_contribution?: string;
    definition_contribution?: string;
    total_change: string;
    reconciles: boolean;
  } | null;
}

export async function runMetricTraceDemo(token?: string | null) {
  return apiFetch<MetricTraceDemoResult>("/api/v1/metrictrace/demo", token, { method: "POST" });
}

export interface ReplayOptions {
  dataset_versions: Array<{ id: string; source_id: string; source_name: string; connection_id?: string | null; captured_at: string; content_hash: string }>;
  metric_definitions: Array<{ id: string; metric_id: string; metric_name: string; version: string; sql_hash: string; unit?:string; currency?:string|null }>;
}

export interface ReplayWorkspace {
  workspace_id: string;
  options: ReplayOptions;
}

export async function getReplayWorkspace(token?: string | null) {
  return readWorkspaceJson<ReplayWorkspace>(API_URL + "/api/v1/metrictrace/replay-workspace", token, {accept:value=>{
    const candidate=value as Partial<ReplayWorkspace>;
    return typeof candidate.workspace_id==="string" && candidate.workspace_id.length>0 && Array.isArray(candidate.options?.dataset_versions) && Array.isArray(candidate.options?.metric_definitions);
  }});
}

export interface SystemHealth { queue: { status_counts: Record<string, number>; pending_count: number; running_count: number; failed_count: number; oldest_pending_at: string | null; }; components: Array<{ component: "worker" | "scheduler"; status: "healthy" | "stale" | "not_observed"; last_heartbeat_at: string | null; }>; limitations: string[]; }
export async function getSystemHealth(workspaceId: string, token?: string | null) { return apiFetch<SystemHealth>(`/api/v1/metrictrace/system-health?workspace_id=${encodeURIComponent(workspaceId)}`, token); }
export interface DeploymentVersion { app_version: string; api_contract_version: string; commit_sha: string | null; build_timestamp: string | null; environment: string; python_version: string; features: string[]; }
export async function getDeploymentVersion() { return apiFetch<DeploymentVersion>("/api/v1/version"); }
export interface MetricWatchPolicy {
  operator: "above" | "below";
  threshold: string;
  max_age_seconds: number;
  destination: "in_app" | "self_email_draft" | "self_calendar_draft";
}
export interface MetricWatchReceipt {
  code?: string; status?: string; value?: string; threshold?: string; operator?: string;
  evidence?: { dataset_version_id?: string; definition_id?: string; snapshot_at?: string; content_hash?: string; sql_hash?: string };
  draft?: { destination?: string; status?: string; title?: string; body?: string };
}
export interface WatchObservation {
  id: string; schedule_id: string | null; result: string | null; status: string; warnings: MetricWatchReceipt[]; created_at: string;
}
export async function listWatchObservations(workspaceId: string, definitionId: string, token?: string | null) {
  return apiFetch<{ observations: WatchObservation[] }>(`/api/v1/metrictrace/observations?workspace_id=${encodeURIComponent(workspaceId)}&definition_id=${encodeURIComponent(definitionId)}&limit=50`, token);
}
export interface ObservationSchedule { id: string; workspace_id: string; definition_id: string; source_id: string; interval_seconds: number; alert_policy?: MetricWatchPolicy | null; is_active: boolean; last_enqueued_at: string | null; created_at: string; updated_at: string; }
export interface DailyMetricAttempt {
  id: string; dataset_version_id: string; status: string; result: string | null; created_at: string;
  watch_status: string | null; operator: string | null; threshold: string | null; snapshot_at: string | null;
}
export interface DailyMetricEntry {
  schedule_id: string; definition_id: string; source_id: string; metric_name: string;
  definition_version: string; unit: string; currency: string | null; source_name: string;
  interval_seconds: number; policy: MetricWatchPolicy | null; last_enqueued_at: string | null;
  latest_ready_version_id: string | null; latest_attempt: DailyMetricAttempt | null;
  latest_substantive: DailyMetricAttempt | null; attempt_window_full: boolean;
}
export interface DailyMetricInbox { entries: DailyMetricEntry[]; has_more: boolean; recent_attempt_limit: number }
export async function getDailyMetricInbox(workspaceId: string, token?: string | null) {
  return readWorkspaceJson<DailyMetricInbox>(API_URL + `/api/v1/metrictrace/daily-metric-inbox?workspace_id=${encodeURIComponent(workspaceId)}&limit=50`, token, {accept:value=>Array.isArray((value as Partial<DailyMetricInbox>).entries)});
}
export async function listObservationSchedules(workspaceId: string, token?: string | null) { return apiFetch<{ schedules: ObservationSchedule[] }>(`/api/v1/metrictrace/observation-schedules?workspace_id=${encodeURIComponent(workspaceId)}`, token); }
export async function createObservationSchedule(input: { workspace_id: string; definition_id: string; source_id: string; interval_seconds: number; alert_policy?: MetricWatchPolicy }, token?: string | null) { return apiFetch<ObservationSchedule>("/api/v1/metrictrace/observation-schedules", token, { method: "POST", body: JSON.stringify(input) }); }
export async function deactivateObservationSchedule(workspaceId: string, scheduleId: string, token?: string | null) { return apiFetch<ObservationSchedule>(`/api/v1/metrictrace/observation-schedules/${encodeURIComponent(scheduleId)}?workspace_id=${encodeURIComponent(workspaceId)}`, token, { method: "DELETE" }); }

export async function getReplayOptions(workspaceId: string, token?: string | null) {
  return apiFetch<ReplayOptions>(`/api/v1/metrictrace/replay-options?workspace_id=${encodeURIComponent(workspaceId)}`, token);
}

export interface ReplayStatus {
  replay_id: string;
  status: string;
  attribution: MetricTraceDemoResult["attribution"];
  cells: Array<Omit<MetricTraceReplayCell, "status"> & { id: string; status: string; duration_ms: number; job_id: string | null; retryable: boolean; dataset_version_id?:string; definition_id?:string; content_hash?:string; sql_hash?:string; unit?:string; currency?:string|null }>;
}

export async function submitReplay(
  input: { workspace_id: string; old_version_id: string; new_version_id: string; old_definition_id: string; new_definition_id: string },
  token?: string | null,
) {
  return apiFetch<{ replay_id: string; status: string }>("/api/v1/metrictrace/replays", token, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getReplay(replayId: string, token?: string | null) {
  return apiFetch<ReplayStatus>(`/api/v1/metrictrace/replays/${encodeURIComponent(replayId)}`, token);
}

export async function cancelReplay(replayId: string, token?: string | null) {
  return apiFetch<{ replay_id: string; status: string }>(`/api/v1/metrictrace/replays/${encodeURIComponent(replayId)}`, token, {
    method: "DELETE",
  });
}

export interface PostgresDiscoveredTable {
  schema: string;
  table: string;
  primary_key: string[];
  columns: Array<{ column_name: string; data_type: string; is_nullable: string }>;
  capture_supported: boolean;
  unsupported_reason: string | null;
}

export interface MetricSourceRead {
  id: string;
  name: string;
  source_type: string;
  connection_id: string | null;
  capture_status: string;
  tables: Array<{ schema: string; table: string }>;
  schedule_seconds: number | null;
  version_count: number;
  latest_version_id: string | null;
  latest_captured_at: string | null;
}

export async function discoverPostgresTables(input: { workspace_id: string; connection_id: string }, token?: string | null) {
  return apiFetch<{ tables: PostgresDiscoveredTable[] }>("/api/v1/metrictrace/sources/postgresql/discover", token, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function listMetricSources(workspaceId: string, token?: string | null) {
  return readWorkspaceJson<{ sources: MetricSourceRead[] }>(API_URL + `/api/v1/metrictrace/sources?workspace_id=${encodeURIComponent(workspaceId)}`, token, {accept:value=>Array.isArray((value as {sources?:unknown}).sources)});
}

export interface MetricIncidentRead { id: string; title: string; status: string; evidence_fingerprint: string; transition_history: Array<{ from: string; to: string; at: string }>; created_at: string; updated_at: string; }
export interface IncidentNotificationTarget { id: string; plugin_id: "slack"; channel: string | null; is_active: boolean; created_at: string; updated_at: string; }
export interface WorkspaceAuditEvent { id: string; event_type: string; resource_type: string; resource_id: string; metadata: Record<string, unknown>; created_at: string; }
export async function listMetricIncidents(workspaceId: string, token?: string | null) {
  return apiFetch<{ incidents: MetricIncidentRead[] }>(`/api/v1/metrictrace/incidents?workspace_id=${encodeURIComponent(workspaceId)}`, token);
}
export async function transitionMetricIncident(id: string, status: "ACKNOWLEDGED" | "INVESTIGATING" | "RESOLVED" | "REOPENED", token?: string | null) {
  return apiFetch<{ id: string; status: string }>(`/api/v1/metrictrace/incidents/${encodeURIComponent(id)}/transition`, token, { method: "POST", body: JSON.stringify({ status }) });
}
export async function listIncidentNotificationTargets(workspaceId: string, token?: string | null) {
  return apiFetch<{ targets: IncidentNotificationTarget[] }>(`/api/v1/metrictrace/incident-notification-targets?workspace_id=${encodeURIComponent(workspaceId)}`, token);
}
export async function createIncidentNotificationTarget(input: { workspace_id: string; channel?: string }, token?: string | null) {
  return apiFetch<IncidentNotificationTarget>("/api/v1/metrictrace/incident-notification-targets", token, { method: "POST", body: JSON.stringify(input) });
}
export async function deactivateIncidentNotificationTarget(workspaceId: string, targetId: string, token?: string | null) {
  return apiFetch<IncidentNotificationTarget>(`/api/v1/metrictrace/incident-notification-targets/${encodeURIComponent(targetId)}?workspace_id=${encodeURIComponent(workspaceId)}`, token, { method: "DELETE" });
}
export async function listWorkspaceAuditEvents(workspaceId: string, limit = 20, token?: string | null) {
  return apiFetch<{ events: WorkspaceAuditEvent[] }>(`/api/v1/metrictrace/audit-events?workspace_id=${encodeURIComponent(workspaceId)}&limit=${limit}`, token);
}

export async function createPostgresSource(input: {
  workspace_id: string;
  connection_id: string;
  name: string;
  tables: Array<{ schema: string; table: string }>;
  schedule_seconds?: number;
  cdc_ingestion_enabled?: boolean;
}, token?: string | null) {
  return apiFetch<{ source_id: string; status: string; source_type: string }>("/api/v1/metrictrace/sources/postgresql", token, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function capturePostgresSource(sourceId: string, workspaceId: string, token?: string | null) {
  return apiFetch<{ job_id: string; status: string; source_id: string }>(`/api/v1/metrictrace/sources/${encodeURIComponent(sourceId)}/captures?workspace_id=${encodeURIComponent(workspaceId)}`, token, {
    method: "POST",
  });
}

export async function getPostgresCapture(sourceId: string, jobId: string, workspaceId: string, token?: string | null) {
  return apiFetch<{ job_id: string; source_id: string; status: string; error: { category: string; message: string } | null; result: { dataset_version_id?: string; row_count?: number } | null }>(`/api/v1/metrictrace/sources/${encodeURIComponent(sourceId)}/captures/${encodeURIComponent(jobId)}?workspace_id=${encodeURIComponent(workspaceId)}`, token);
}

export interface DatasetDiffResult {
  old_version_id: string;
  new_version_id: string;
  old_table: { schema: string; table: string } | null;
  new_table: { schema: string; table: string } | null;
  comparison: {
    fingerprint: string;
    schema_changes: Array<{ kind: string; column: string; old_type?: string; new_type?: string }>;
    key_validation: Record<string, { duplicate_key_groups: number; null_key_rows: number }> | null;
    summary: { mode: string; comparable: boolean; reason?: string; inserted?: number; deleted?: number; modified?: number; unchanged?: number };
    records: Array<{ kind: string; key: Record<string, unknown>; changed_columns: string[]; old: Record<string, unknown>; new: Record<string, unknown> }>;
  };
}

export async function compareDatasetVersions(input: {
  workspace_id: string;
  old_version_id: string;
  new_version_id: string;
  key_columns: string[];
  old_table?: { schema: string; table: string };
  new_table?: { schema: string; table: string };
  limit?: number;
  offset?: number;
}, token?: string | null) {
  return apiFetch<DatasetDiffResult>("/api/v1/metrictrace/dataset-diff", token, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export interface SqlRegressionResult {
  dataset_version_id: string;
  table: { schema: string; table: string } | null;
  regression: {
    status: "PASS" | "FAIL";
    baseline: { value: string; duration_ms: number; normalized_sql: string };
    candidate: { value: string; duration_ms: number; normalized_sql: string };
    difference: { absolute: string; percent: string | null };
    gates: Array<{ type: string; limit: string; actual: string | null; status: "PASS" | "FAIL" | "ERROR"; message?: string }>;
    static_sql_changed: boolean;
    fingerprint: string;
  };
}

export async function checkSqlRegression(input: {
  workspace_id: string;
  dataset_version_id: string;
  baseline_sql: string;
  candidate_sql: string;
  table?: { schema: string; table: string };
  max_absolute_difference?: string;
  max_percent_difference?: string;
  parameters?: Record<string, string | number | boolean | null>;
}, token?: string | null) {
  return apiFetch<SqlRegressionResult>("/api/v1/metrictrace/sql-regression", token, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export interface JoinAuditResult {
  dataset_version_id: string;
  tables: Array<{ schema: string; table: string; sql_name: string }>;
  audit: {
    supported: boolean;
    joins: Array<{ join_index: number; join_type: string; left: { table: string; columns: string[]; profile: { rows: number; distinct_non_null_keys: number; duplicate_key_groups: number; null_key_rows: number } }; right: { table: string; columns: string[]; profile: { rows: number; distinct_non_null_keys: number; duplicate_key_groups: number; null_key_rows: number } }; joined_rows: number; unmatched_left_rows: number; unmatched_right_rows: number; potential_aggregate_amplification: boolean; interpretation: string }>;
    uncertainty: Array<{ join_index: number; reason: string }>;
    aggregations: string[];
  };
}

export async function auditSqlJoins(input: { workspace_id: string; dataset_version_id: string; sql: string }, token?: string | null) {
  return apiFetch<JoinAuditResult>("/api/v1/metrictrace/join-audit", token, { method: "POST", body: JSON.stringify(input) });
}

export interface MetricContractRead {
  id: string;
  name: string;
  version: number;
  definition_hash: string;
  contracts: Array<Record<string, unknown>>;
  created_at: string;
  latest_evaluation: ContractEvaluation | null;
}

export interface ContractEvaluation {
  id: string;
  status: "PASS" | "FAIL" | "ERROR";
  dataset_version_id: string;
  input_fingerprint: string;
  report: {
    dataset_content_hash: string;
    tables: Array<{ schema: string; table: string; sql_name: string }>;
    report: {
      summary: Record<string, number | boolean>;
      outcomes: Array<{ id: string; type: string; severity: string; status: "PASS" | "FAIL" | "ERROR" | "NOT_EVALUATED"; message: string; evidence: Record<string, unknown> }>;
    };
  };
  created_at: string;
}

export async function listMetricContracts(workspaceId: string, token?: string | null) {
  return apiFetch<{ contracts: MetricContractRead[] }>(`/api/v1/metrictrace/contracts?workspace_id=${encodeURIComponent(workspaceId)}`, token);
}

export async function createMetricContract(input: { workspace_id: string; name: string; contracts: Array<Record<string, unknown>> }, token?: string | null) {
  return apiFetch<{ contract: MetricContractRead }>("/api/v1/metrictrace/contracts", token, { method: "POST", body: JSON.stringify(input) });
}

export async function evaluateMetricContract(contractId: string, input: { workspace_id: string; dataset_version_id: string }, token?: string | null) {
  return apiFetch<{ contract: MetricContractRead; evaluation: ContractEvaluation }>(`/api/v1/metrictrace/contracts/${encodeURIComponent(contractId)}/evaluations`, token, { method: "POST", body: JSON.stringify(input) });
}

export interface ShadowExecutionResult {
  id: string;
  status: "PASS" | "FAIL";
  policy_id: string;
  input_fingerprint: string;
  report: {
    dataset_content_hash: string;
    policy_hash: string;
    regression: SqlRegressionResult["regression"];
    required_contract: { id: string; definition_hash: string; report: ContractEvaluation["report"]["report"] } | null;
  };
}

export async function createRegressionPolicy(input: {
  workspace_id: string;
  name: string;
  max_absolute_difference?: string;
  max_percent_difference?: string;
  required_contract_id?: string;
}, token?: string | null) {
  return apiFetch<{ policy_id: string; version: number; definition_hash: string }>("/api/v1/metrictrace/regression-policies", token, { method: "POST", body: JSON.stringify(input) });
}

export async function executeShadowRun(input: {
  workspace_id: string;
  policy_id: string;
  baseline_definition_id: string;
  candidate_definition_id: string;
  dataset_version_id: string;
  table?: { schema: string; table: string };
}, token?: string | null) {
  return apiFetch<ShadowExecutionResult>("/api/v1/metrictrace/shadow-executions", token, { method: "POST", body: JSON.stringify(input) });
}

export async function promoteMetricDefinition(definitionId: string, input: { workspace_id: string; shadow_execution_id: string }, token?: string | null) {
  return apiFetch<{ promotion_id: string; candidate_definition_id: string; previous_definition_id: string | null; evidence_fingerprint: string }>(`/api/v1/metrictrace/metric-definitions/${encodeURIComponent(definitionId)}/promotions`, token, { method: "POST", body: JSON.stringify(input) });
}

export interface DecisionReceiptResult {
  id: string;
  replay_id: string;
  integrity_sha256: string;
  created_at: string;
  verification: { valid: boolean; integrity_valid: boolean; reconciliation_valid: boolean; missing_fields: string[]; note: string };
  evidence_availability: { status: "AVAILABLE" | "MISSING_EVIDENCE"; items: Array<{ cell: string; kind: "dataset" | "definition"; state: "AVAILABLE" | "MISSING" | "HASH_MISMATCH" }>; note: string };
  receipt: { scope: string; replay_id: string; created_at: string; attribution: { total_change: string; reconciles: boolean }; cells: Record<string, { result: string; duration_ms: number; execution_fingerprint: string; definition: { id: string; sql_hash: string }; dataset: { id: string; content_hash: string } }>; contract_outcomes: Array<{ contract_id: string; definition_hash: string; dataset_version_id: string; status: string; outcomes: Array<{ id: string; status: string }> }>; limitations: string[] };
}

export async function createDecisionReceipt(replayId: string, token?: string | null) {
  return apiFetch<DecisionReceiptResult>(`/api/v1/metrictrace/replays/${encodeURIComponent(replayId)}/decision-receipt`, token, { method: "POST" });
}

export async function getDecisionReceipt(receiptId: string, token?: string | null) {
  return apiFetch<DecisionReceiptResult>(`/api/v1/metrictrace/decision-receipts/${encodeURIComponent(receiptId)}`, token);
}

export interface MetricLineageSnapshotResult {
  id: string;
  definition_id: string;
  dataset_version_id: string;
  fingerprint: string;
  created_at: string;
  lineage: {
    source_tables: string[];
    output_columns: Array<{ name: string; expression: string; source_columns: Array<{ relation: string | null; column: string; relation_kind: string }>; transformations: string[] }>;
    uncertainty: Array<{ kind: string; detail: string }>;
    binding: { definition_hash: string; dataset_content_hash: string; authorized_tables: string[] };
  };
}

export async function snapshotMetricLineage(definitionId: string, input: { workspace_id: string; dataset_version_id: string }, token?: string | null) {
  return apiFetch<MetricLineageSnapshotResult>(`/api/v1/metrictrace/metric-definitions/${encodeURIComponent(definitionId)}/lineage`, token, { method: "POST", body: JSON.stringify(input) });
}

// ── PDF document analysis ────────────────────────────────────────────────────

/**
 * Upload a PDF and stream back business insights.
 *
 * Returns the raw `Response` so the caller can pipe it through
 * `consumeEventStream`. The backend streams SSE events in the same format as
 * /queries/run, plus an extra "pdf_context" event emitted first with the
 * extracted question and document summary.
 */
export async function analyzePdf(
  file: File | File[],
  connectionId?: string | null,
  sessionId?: string | null,
  token?: string | null,
  question?: string | null,
  mode: string = "auto",
): Promise<Response> {
  const files = Array.isArray(file) ? file : [file];
  if (files.length === 0) {
    throw new Error("Attach at least one document or dataset file.");
  }
  const formData = new FormData();
  // The backend treats `file` as the primary document and `files` as ordered
  // companions. This preserves the chat attachment list instead of silently
  // dropping every file after the first.
  formData.append("file", files[0]);
  for (const companion of files.slice(1)) {
    formData.append("files", companion);
  }
  if (connectionId) formData.append("connection_id", connectionId);
  if (sessionId) formData.append("session_id", sessionId);
  if (question && question.trim()) formData.append("question", question.trim());
  formData.append("mode", mode);

  const url = `${API_URL}/api/v1/documents/analyze`;
  const headers: HeadersInit = token ? { Authorization: `Bearer ${token}` } : {};

  const response = await fetch(url, {
    method: "POST",
    headers,
    body: formData,
  });

  if (!response.ok) {
    throw await parseApiErrorResponse(response, {
      endpoint: "/api/v1/documents/analyze",
      hasAttachments: true,
      hasConnection: Boolean(connectionId),
    });
  }

  return response;
}

export interface PdfContextEvent {
  filename: string;
  question: string;
  context_summary: string;
  page_count: number;
  operating_mode?: string;
  interaction_mode?: string;
  claim_count?: number;
  document_id?: string;
}

export interface DocumentParsedEvent {
  document_id: string;
  filename: string;
  page_count: number;
  document_kind: string;
  extraction_status: string;
  readiness_status: string;
  warnings: string[];
}

export interface ReportedClaim {
  claim_id: string;
  claim_text: string;
  metric_name: string | null;
  numerical_value: string | null;
  unit: string | null;
  direction: "increase" | "decrease" | "flat" | "unknown";
  comparison_period: string | null;
  validation_status: string;
  evidence_type: string;
  citation: {
    document_id: string;
    content_hash: string;
    page_number: number;
    section_id: string | null;
    excerpt: string;
    extraction_method: string;
  };
}

export interface BusinessContext {
  business_objective: string;
  primary_questions: string[];
  secondary_questions: string[];
  relevant_metrics: string[];
  time_periods: string[];
  currency_and_units: string[];
  reported_claims: ReportedClaim[];
  extracted_numerical_evidence: Record<string, string | number | null>[];
  potentially_relevant_capabilities: string[];
  missing_inputs: string[];
  ambiguities: string[];
  source_citations: unknown[];
}

// ── Investigation API ─────────────────────────────────────────────────────────

export interface InvestigationCreate {
  question: string;
  document_id?: string | null;
  connection_id?: string | null;
  operating_mode?: string;
  interaction_mode?: string;
  workspace_id?: string | null;
}

export interface TaskRead {
  id: string;
  task_key: string;
  capability_id: string;
  title: string;
  depends_on: string[];
  status: "pending" | "running" | "completed" | "failed" | "skipped";
  inputs: Record<string, unknown>;
  output: Record<string, unknown> | null;
  evidence_refs: unknown[];
  warnings: string[];
  duration_ms: number;
  started_at: string | null;
  completed_at: string | null;
}

export interface InvestigationSummary {
  id: string;
  workspace_id: string;
  title: string;
  question: string;
  operating_mode: string;
  interaction_mode: string;
  status: "planned" | "running" | "completed" | "partial" | "failed";
  document_ids: string[];
  task_count: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface InvestigationDetail extends InvestigationSummary {
  context: Partial<BusinessContext>;
  plan: { tasks: { task_key: string; capability_id: string; title: string; depends_on: string[] }[] };
  hypotheses: unknown[];
  claims: ReportedClaim[];
  insights: { text: string }[];
  report: Record<string, unknown> | null;
  resource_usage: Record<string, unknown>;
  error_message: string | null;
  tasks: TaskRead[];
}

export async function createInvestigation(
  body: InvestigationCreate,
  token?: string | null,
): Promise<InvestigationDetail> {
  return apiFetch<InvestigationDetail>("/api/v1/investigations", token, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listInvestigations(
  token?: string | null,
): Promise<InvestigationSummary[]> {
  return apiFetch<InvestigationSummary[]>("/api/v1/investigations", token);
}

export async function getInvestigation(
  id: string,
  token?: string | null,
): Promise<InvestigationDetail> {
  return apiFetch<InvestigationDetail>(`/api/v1/investigations/${id}`, token);
}

export async function executeInvestigation(
  id: string,
  token?: string | null,
): Promise<Response> {
  const url = `${API_URL}/api/v1/investigations/${id}/execute`;
  const headers: HeadersInit = token ? { Authorization: `Bearer ${token}` } : {};
  const response = await fetch(url, { method: "POST", headers });
  if (!response.ok) {
    throw await parseApiErrorResponse(response, { endpoint: `/api/v1/investigations/${id}/execute` });
  }
  return response;
}

// ─── Chat Plugins / Connectors ──────────────────────────────────────────────

export interface PluginInfo {
  id: "gmail" | "gcalendar" | "gsheets" | "gdrive" | "slack" | "notion" | string;
  name: string;
  description: string;
  category: string;
  auth_type: "oauth2" | "token";
  oauth_configured: boolean;
  connected: boolean;
  status: string;
  account_label: string | null;
  capabilities: string[];
  setup_hint: string;
  token_label: string;
  supports_webhook: boolean;
  last_used_at: string | null;
}

export interface PluginActionResponse {
  plugin_id: string;
  action: string;
  success: boolean;
  summary: string;
  items: Record<string, unknown>[];
  data?: Record<string, unknown> | null;
}

export async function listPlugins(token?: string | null): Promise<PluginInfo[]> {
  return apiFetch<PluginInfo[]>("/api/v1/plugins", token);
}

export async function connectPlugin(
  pluginId: string,
  payload: { token: string; auth_type?: "token" | "webhook"; account_label?: string },
  token?: string | null,
): Promise<PluginInfo> {
  return apiFetch<PluginInfo>(`/api/v1/plugins/${pluginId}/connect`, token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function disconnectPlugin(
  pluginId: string,
  token?: string | null,
): Promise<{ disconnected: boolean; plugin_id: string }> {
  return apiFetch<{ disconnected: boolean; plugin_id: string }>(`/api/v1/plugins/${pluginId}`, token, {
    method: "DELETE",
  });
}

export async function startGoogleOAuth(
  pluginId: string,
  token?: string | null,
): Promise<{ auth_url: string; plugin_id: string }> {
  return apiFetch<{ auth_url: string; plugin_id: string }>(
    `/api/v1/plugins/oauth/google/start?plugin_id=${encodeURIComponent(pluginId)}`,
    token,
  );
}

export async function executePluginAction(
  pluginId: string,
  action: string,
  params: Record<string, unknown> = {},
  token?: string | null,
  confirmed = false,
): Promise<PluginActionResponse> {
  return apiFetch<PluginActionResponse>(`/api/v1/plugins/${pluginId}/action`, token, {
    method: "POST",
    body: JSON.stringify({ action, params, confirmed }),
  });
}

export interface MetricInvestigationResult {
 investigation_id:string; status:string;
 report:{kind:string;receipt_id:string;receipt_integrity_sha256:string;replay_id:string;metric_context:{metric:string;source:string;unit:string;currency:string|null;old_capture:string;new_capture:string}|null;findings:Array<{kind:string;value:string;evidence_path:string}>;stages:Array<{key:string;title:string;status:string;evidence:string[];output:Record<string,unknown>}>;warnings:string[];insights:string[];tasks_completed:number;tasks_skipped:number;ai:{status:string;priority:string|null}};
}
export function runMetricInvestigation(replayId:string,input:{key_columns:string[];table?:{schema:string;table:string};use_ai:boolean},token?:string|null){
 return apiFetch<MetricInvestigationResult>(`/api/v1/metrictrace/replays/${encodeURIComponent(replayId)}/investigate`,token,{method:"POST",body:JSON.stringify(input)});
}
