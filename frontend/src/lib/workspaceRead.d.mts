export class WorkspaceReadError extends Error {
  readonly kind: "http" | "timeout" | "invalid" | "unavailable";
  readonly status: number | null;
  constructor(kind: WorkspaceReadError["kind"], status?: number | null);
}
export function readWorkspaceJson<T>(url: string, token?: string | null, options?: {timeoutMs?: number;fetchImpl?: typeof fetch;accept?: (value: unknown) => boolean}): Promise<T>;
