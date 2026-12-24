// IDs only: never persist tokens, connection credentials, source rows, or errors.
export type CaptureRequest = { requestId: string; jobId?: string; previousJobId?: string | null; terminal?: boolean };
export type CaptureStorage = Pick<Storage, "getItem" | "setItem">;
export type CaptureScope = { userId: string; workspaceId: string; sourceId: string };
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
function isUuid(value: unknown): value is string { return typeof value === "string" && uuid.test(value); }
function isPlainRecord(value: unknown): value is Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const prototype = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null;
}
function own(value: object, property: string): boolean { return Object.prototype.hasOwnProperty.call(value, property); }
function key(scope: CaptureScope) {
  if (!scope.userId || !scope.workspaceId || !scope.sourceId) throw new Error("Missing capture scope");
  return "metrictrace.capture.v1:" + JSON.stringify([scope.userId, scope.workspaceId, scope.sourceId]);
}
export function readCaptureRequest(storage: CaptureStorage, scope: CaptureScope): CaptureRequest | null {
  const raw = storage.getItem(key(scope));
  if (raw === null) return null;
  const data = JSON.parse(raw);
  if (!data || typeof data.requestId !== "string" || !uuid.test(data.requestId) ||
      (data.jobId !== undefined && (typeof data.jobId !== "string" || !uuid.test(data.jobId))) ||
      (data.previousJobId !== undefined && data.previousJobId !== null && (typeof data.previousJobId !== "string" || !uuid.test(data.previousJobId))) ||
      (data.terminal !== undefined && (typeof data.terminal !== "boolean" || !data.jobId))) {
    throw new Error("Stored capture request cannot be recovered safely");
  }
  return { requestId: data.requestId, ...(data.jobId ? { jobId: data.jobId } : {}), ...(data.previousJobId !== undefined ? { previousJobId: data.previousJobId } : {}), ...(data.terminal ? { terminal: true } : {}) };
}
function persist(storage: CaptureStorage, scope: CaptureScope, record: CaptureRequest) {
  storage.setItem(key(scope), JSON.stringify(record));
  return record;
}
// Retry always reuses an unresolved request. A fresh ID is admitted only for
// an intentional new action, with current authorization and idle source.
export function beginCaptureRequest(storage: CaptureStorage, scope: CaptureScope, allowNew: boolean, newId: () => string, previousJobId?: string | null): CaptureRequest {
  const existing = readCaptureRequest(storage, scope);
  if (existing && !existing.terminal) return existing;
  if (!allowNew) throw new Error("New durable capture is unavailable");
  const requestId = newId();
  if (!isUuid(requestId) || (previousJobId !== undefined && previousJobId !== null && !isUuid(previousJobId))) throw new Error("Invalid capture request identity");
  return persist(storage, scope, { requestId, ...(previousJobId !== undefined ? { previousJobId } : {}) });
}
export function recordCaptureJob(storage: CaptureStorage, scope: CaptureScope, requestId: string, jobId: string): CaptureRequest {
  const current = readCaptureRequest(storage, scope);
  if (!current || current.requestId !== requestId || !isUuid(jobId) || (current.jobId && current.jobId !== jobId)) {
    throw new Error("Capture identity changed");
  }
  return persist(storage, scope, { ...current, jobId });
}
export function markCaptureTerminal(storage: CaptureStorage, scope: CaptureScope, requestId: string, jobId: string, status: string): CaptureRequest | null {
  const current = readCaptureRequest(storage, scope);
  if (!current || current.requestId !== requestId || current.jobId !== jobId || !["SUCCEEDED", "FAILED", "CANCELLED"].includes(status)) return current;
  return persist(storage, scope, { ...current, terminal: true });
}

const validCaptureStatuses = new Set(["QUEUED", "RUNNING", "RETRY_WAIT", "SUCCEEDED", "FAILED", "CANCELLED"]);
export function validateCaptureStatus<T extends {source_id:string;job_id:string;status:string}>(value:T,sourceId:string,jobId?:string):T {
  if (!isPlainRecord(value) || !own(value,"source_id") || !own(value,"job_id") || !own(value,"status") ||
      typeof value.source_id !== "string" || value.source_id !== sourceId || !isUuid(value.job_id) ||
      (jobId !== undefined && value.job_id !== jobId) || typeof value.status !== "string" || !validCaptureStatuses.has(value.status)) {
    throw new Error("Capture response identity or status is invalid");
  }
  return value;
}
export type ServerCapture = { request_id: string; job_id: string; status: string };
// JSON null is the only affirmative assertion of empty history. Do not use
// truthiness, optional chaining, or regexp coercion to admit unknown records.
function validateLatestCapture(value: unknown): ServerCapture | null {
  if (value === null) return null;
  if (!isPlainRecord(value) || !own(value,"request_id") || !own(value,"job_id") || !own(value,"status") ||
      !isUuid(value.request_id) || !isUuid(value.job_id) || typeof value.status !== "string" || !validCaptureStatuses.has(value.status)) {
    throw new Error("Server recovery identity is invalid");
  }
  return {request_id:value.request_id,job_id:value.job_id,status:value.status};
}
export function validateCaptureRecovery(value: unknown): {latest:ServerCapture|null} {
  if (!isPlainRecord(value) || !own(value,"latest")) throw new Error("Server recovery envelope is invalid");
  return {latest:validateLatestCapture(value.latest)};
}
export function captureLockName(scope: CaptureScope) { return key(scope); }

// Only a current authoritative read may decide whether a stored record can
// be resumed or a new capture can be requested. Reconcile an unknown record
// with the server before allowing the next historical snapshot.
export function reconcileCaptureRequest(storage: CaptureStorage, scope: CaptureScope, response: unknown, allowNew: boolean, newId: () => string): CaptureRequest {
  const latest = validateLatestCapture(response);
  const current = readCaptureRequest(storage, scope);
  if (current && !current.terminal && !current.jobId && latest?.job_id === current.previousJobId && current.previousJobId) return current;
  if (current && !current.terminal && (!latest || current.requestId === latest.request_id)) {
    if (latest) return recordCaptureJob(storage, scope, current.requestId, latest.job_id);
    // A record with a known job cannot disappear from server history safely.
    if (current.jobId || current.previousJobId) throw new Error("Recorded server job could not be reconciled");
    return current.previousJobId === undefined ? persist(storage, scope, {...current, previousJobId:null}) : current;
  }
  if (latest && (!current || current.requestId !== latest.request_id || current.jobId !== latest.job_id || !current.terminal)) {
    // Do not treat the listing's returned status as a terminal confirmation.
    // Resume GET status first; only the explicit next action makes history.
    return persist(storage, scope, { requestId: latest.request_id, jobId: latest.job_id });
  }
  if (current?.terminal && !latest) throw new Error("Previously observed server history is unavailable");
  if (latest && !["SUCCEEDED","FAILED","CANCELLED"].includes(latest.status)) {
    return persist(storage, scope, { requestId: latest.request_id, jobId: latest.job_id });
  }
  return beginCaptureRequest(storage, scope, allowNew, newId, latest?.job_id ?? null);
}
