/**
 * Structured API error normalization for MetricTrace frontend.
 *
 * Ensures raw backend JSON strings (`{"detail":"Method Not Allowed"}`), stack traces,
 * or credentials are never displayed directly to users. Maps HTTP codes and error
 * conditions to user-safe titles, guidance, technical metadata, and recovery actions.
 */

export type ApiErrorCode =
  | "HTTP_405"
  | "INVALID_FILE"
  | "FILE_TOO_LARGE"
  | "UNSUPPORTED_DOCUMENT"
  | "UNREADABLE_PDF"
  | "AUTH_FAILURE"
  | "UNAUTHORIZED_ACCESS"
  | "ENDPOINT_UNAVAILABLE"
  | "DATABASE_UNAVAILABLE"
  | "MODEL_UNAVAILABLE"
  | "TIMEOUT"
  | "STREAM_INTERRUPTED"
  | "HISTORICAL_UNAVAILABLE"
  | "CANCELLED"
  | "INTERNAL_ERROR";

export type ErrorRecoveryAction =
  | "retry"
  | "remove_attachment"
  | "continue_without_document";

export interface StructuredErrorPayload {
  code: ApiErrorCode;
  title: string;
  userMessage: string;
  httpStatus?: number;
  requestId?: string;
  allowHeader?: string;
  endpoint?: string;
  sanitizedDetail?: string;
  retryable: boolean;
  suggestedActions: ErrorRecoveryAction[];
}

export class StructuredApiError extends Error {
  readonly code: ApiErrorCode;
  readonly title: string;
  readonly userMessage: string;
  readonly httpStatus?: number;
  readonly requestId?: string;
  readonly allowHeader?: string;
  readonly endpoint?: string;
  readonly sanitizedDetail?: string;
  readonly retryable: boolean;
  readonly suggestedActions: ErrorRecoveryAction[];

  constructor(payload: StructuredErrorPayload) {
    super(payload.userMessage);
    this.name = "StructuredApiError";
    this.code = payload.code;
    this.title = payload.title;
    this.userMessage = payload.userMessage;
    this.httpStatus = payload.httpStatus;
    this.requestId = payload.requestId;
    this.allowHeader = payload.allowHeader;
    this.endpoint = payload.endpoint;
    this.sanitizedDetail = payload.sanitizedDetail;
    this.retryable = payload.retryable;
    this.suggestedActions = payload.suggestedActions;
  }

  toTechnicalDetails(): string {
    const parts: string[] = [];
    if (this.httpStatus) parts.push(`HTTP ${this.httpStatus}`);
    if (this.code) parts.push(`Code: ${this.code}`);
    if (this.endpoint) parts.push(`Endpoint: ${this.endpoint}`);
    if (this.requestId) parts.push(`Request ID: ${this.requestId}`);
    if (this.allowHeader) parts.push(`Allowed methods: ${this.allowHeader}`);
    if (this.sanitizedDetail) parts.push(`Detail: ${this.sanitizedDetail}`);
    return parts.join(" · ");
  }
}

function sanitizeDetailText(raw: string): string {
  // Never leak stack traces, internal URLs, tokens, or raw JSON wrappers.
  const withoutSecrets = raw
    .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, "Bearer [redacted]")
    .replace(/(postgresql|postgres|sqlite|mysql|mongodb):\/\/[^\s"']+/gi, "[redacted-db-url]")
    .replace(/\s+/g, " ")
    .trim();
  if (withoutSecrets.length > 260) {
    return `${withoutSecrets.slice(0, 257)}…`;
  }
  return withoutSecrets;
}

function extractDetailFromBody(rawBody: string): string {
  const trimmed = rawBody.trim();
  if (!trimmed) return "";
  try {
    const parsed = JSON.parse(trimmed) as Record<string, unknown>;
    if (typeof parsed?.detail === "string") return parsed.detail;
    if (Array.isArray(parsed?.detail) && parsed.detail.length > 0) {
      const first = parsed.detail[0] as Record<string, unknown>;
      if (typeof first?.msg === "string") return first.msg;
    }
    if (typeof parsed?.message === "string") return parsed.message;
    if (typeof parsed?.error === "string") return parsed.error;
  } catch {
    // HTML / plain text fallback (strip HTML tags if a reverse proxy returned HTML)
    if (trimmed.startsWith("<")) {
      return trimmed.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    }
  }
  return trimmed;
}

export async function parseApiErrorResponse(
  response: Response,
  options: { endpoint?: string; hasAttachments?: boolean; hasConnection?: boolean } = {},
): Promise<StructuredApiError> {
  const rawText = await response.text().catch(() => "");
  const extracted = sanitizeDetailText(extractDetailFromBody(rawText));
  const lower = extracted.toLowerCase();
  const status = response.status;
  const requestId =
    response.headers.get("x-request-id") ||
    response.headers.get("request-id") ||
    undefined;
  const allowHeader = response.headers.get("allow") || undefined;

  const baseActions = (allowContinue = false): ErrorRecoveryAction[] => {
    const actions: ErrorRecoveryAction[] = ["retry"];
    if (options.hasAttachments) actions.push("remove_attachment");
    if (allowContinue && options.hasAttachments && options.hasConnection) {
      actions.push("continue_without_document");
    }
    return actions;
  };

  if (status === 405) {
    return new StructuredApiError({
      code: "HTTP_405",
      title: "Upload method not accepted",
      userMessage:
        "Document analysis is currently unavailable. The server did not accept the upload request.",
      httpStatus: 405,
      requestId,
      allowHeader,
      endpoint: options.endpoint,
      sanitizedDetail: extracted || "Method Not Allowed",
      retryable: true,
      suggestedActions: baseActions(true),
    });
  }

  if (status === 413 || lower.includes("exceeds the") || lower.includes("too large")) {
    return new StructuredApiError({
      code: "FILE_TOO_LARGE",
      title: "File exceeds size limit",
      userMessage:
        extracted || "One of the uploaded files exceeds the 10 MB workspace limit.",
      httpStatus: status,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted,
      retryable: false,
      suggestedActions: options.hasAttachments ? ["remove_attachment"] : ["retry"],
    });
  }

  if (status === 415 || lower.includes("unsupported file type")) {
    return new StructuredApiError({
      code: "UNSUPPORTED_DOCUMENT",
      title: "Unsupported file format",
      userMessage:
        extracted ||
        "This file format is not supported. Upload a PDF, CSV, Parquet, JSON, SQL, or text document.",
      httpStatus: status,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted,
      retryable: false,
      suggestedActions: ["remove_attachment"],
    });
  }

  if (status === 401) {
    return new StructuredApiError({
      code: "AUTH_FAILURE",
      title: "Authentication required",
      userMessage:
        "Your session could not be verified. Sign in again and retry the investigation.",
      httpStatus: 401,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted || "Not authenticated",
      retryable: true,
      suggestedActions: ["retry"],
    });
  }

  if (status === 403) {
    return new StructuredApiError({
      code: "UNAUTHORIZED_ACCESS",
      title: "Access denied",
      userMessage:
        "You do not have permission to access the selected workspace, database, or document.",
      httpStatus: 403,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted || "Forbidden",
      retryable: false,
      suggestedActions: baseActions(true),
    });
  }

  if (
    status === 422 &&
    (lower.includes("ocr") ||
      lower.includes("encrypted") ||
      lower.includes("could not read pdf") ||
      lower.includes("zero pages"))
  ) {
    return new StructuredApiError({
      code: "UNREADABLE_PDF",
      title: "PDF cannot be read cleanly",
      userMessage:
        extracted ||
        "This PDF does not contain extractable text (it may be scanned or encrypted).",
      httpStatus: 422,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted,
      retryable: false,
      suggestedActions: baseActions(true),
    });
  }

  if (status === 400 || status === 422) {
    return new StructuredApiError({
      code: "INVALID_FILE",
      title: "Input validation issue",
      userMessage:
        extracted || "The uploaded file or parameters could not be validated.",
      httpStatus: status,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted,
      retryable: false,
      suggestedActions: baseActions(true),
    });
  }

  if (status === 504 || lower.includes("timed out") || lower.includes("timeout")) {
    return new StructuredApiError({
      code: "TIMEOUT",
      title: "Request timed out",
      userMessage:
        "The investigation exceeded the processing time limit. Try a smaller file or narrower question.",
      httpStatus: status,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted,
      retryable: true,
      suggestedActions: baseActions(true),
    });
  }

  if (lower.includes("database") || lower.includes("connection") || lower.includes("postgres")) {
    return new StructuredApiError({
      code: "DATABASE_UNAVAILABLE",
      title: "Database unavailable",
      userMessage:
        extracted || "The connected database could not be reached for query execution.",
      httpStatus: status,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted,
      retryable: true,
      suggestedActions: baseActions(false),
    });
  }

  if (lower.includes("openai") || lower.includes("model") || lower.includes("api key")) {
    return new StructuredApiError({
      code: "MODEL_UNAVAILABLE",
      title: "Model provider unavailable",
      userMessage:
        "The language model provider is currently unavailable. Deterministic capabilities remain available.",
      httpStatus: status,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted,
      retryable: true,
      suggestedActions: baseActions(false),
    });
  }

  if (status === 404 || status === 502 || status === 503) {
    return new StructuredApiError({
      code: "ENDPOINT_UNAVAILABLE",
      title: "Investigation service unavailable",
      userMessage:
        status === 404
          ? "The requested analysis endpoint was not found on the active backend."
          : "Unable to reach the analytical backend service. Please check backend availability and retry.",
      httpStatus: status,
      requestId,
      endpoint: options.endpoint,
      sanitizedDetail: extracted || response.statusText,
      retryable: true,
      suggestedActions: baseActions(true),
    });
  }

  return new StructuredApiError({
    code: "INTERNAL_ERROR",
    title: "Investigation failed",
    userMessage:
      extracted || "An unexpected server error interrupted the investigation.",
    httpStatus: status,
    requestId,
    endpoint: options.endpoint,
    sanitizedDetail: extracted || response.statusText,
    retryable: true,
    suggestedActions: baseActions(true),
  });
}

export function normalizeCaughtError(
  error: unknown,
  options: { endpoint?: string; hasAttachments?: boolean; hasConnection?: boolean } = {},
): StructuredApiError {
  if (error instanceof StructuredApiError) {
    return error;
  }

  if (error instanceof DOMException && error.name === "AbortError") {
    return new StructuredApiError({
      code: "CANCELLED",
      title: "Investigation cancelled",
      userMessage: "The active investigation was cancelled before completion.",
      endpoint: options.endpoint,
      retryable: true,
      suggestedActions: ["retry"],
    });
  }

  const rawMsg = error instanceof Error ? error.message : String(error ?? "");
  const clean = sanitizeDetailText(extractDetailFromBody(rawMsg));
  const lower = clean.toLowerCase();

  if (lower.includes("405") || lower.includes("method not allowed")) {
    return new StructuredApiError({
      code: "HTTP_405",
      title: "Upload method not accepted",
      userMessage:
        "Document analysis is currently unavailable. The server did not accept the upload request.",
      httpStatus: 405,
      endpoint: options.endpoint,
      sanitizedDetail: clean,
      retryable: true,
      suggestedActions: options.hasAttachments
        ? options.hasConnection
          ? ["retry", "remove_attachment", "continue_without_document"]
          : ["retry", "remove_attachment"]
        : ["retry"],
    });
  }

  if (lower.includes("stream") && (lower.includes("interrupt") || lower.includes("ended") || lower.includes("abort"))) {
    return new StructuredApiError({
      code: "STREAM_INTERRUPTED",
      title: "Event stream interrupted",
      userMessage:
        "The live investigation stream disconnected before completion. Retry to re-run safely.",
      endpoint: options.endpoint,
      sanitizedDetail: clean,
      retryable: true,
      suggestedActions: options.hasAttachments ? ["retry", "remove_attachment"] : ["retry"],
    });
  }

  if (lower.includes("failed to fetch") || lower.includes("networkerror") || lower.includes("network")) {
    return new StructuredApiError({
      code: "ENDPOINT_UNAVAILABLE",
      title: "Network connection error",
      userMessage:
        "Could not connect to the backend service. Verify the server is running and try again.",
      endpoint: options.endpoint,
      sanitizedDetail: clean,
      retryable: true,
      suggestedActions: options.hasAttachments ? ["retry", "remove_attachment"] : ["retry"],
    });
  }

  return new StructuredApiError({
    code: "INTERNAL_ERROR",
    title: "Investigation error",
    userMessage: clean || "Something went wrong while running the investigation.",
    endpoint: options.endpoint,
    sanitizedDetail: clean,
    retryable: true,
    suggestedActions: options.hasAttachments
      ? options.hasConnection
        ? ["retry", "remove_attachment", "continue_without_document"]
        : ["retry", "remove_attachment"]
      : ["retry"],
  });
}
