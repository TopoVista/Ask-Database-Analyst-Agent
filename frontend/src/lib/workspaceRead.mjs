/** A bounded, read-only status request. Never retries or displays backend response bodies. */
export class WorkspaceReadError extends Error {
  constructor(kind, status = null) {
    super(kind === "timeout" ? "Workspace read timed out." : status === null ? "Workspace read unavailable." : `Workspace read HTTP ${status}.`);
    this.name = "WorkspaceReadError";
    this.kind = kind;
    this.status = status;
  }
}

export async function readWorkspaceJson(url, token, {timeoutMs = 20000, fetchImpl = fetch, accept = () => true} = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  try {
    const response = await fetchImpl(url, {method: "GET", headers, cache: "no-store", signal: controller.signal});
    if (!response.ok) throw new WorkspaceReadError("http", response.status);
    const value = await response.json();
    if (value === null || typeof value !== "object" || !accept(value)) throw new WorkspaceReadError("invalid");
    return value;
  } catch (error) {
    if (controller.signal.aborted) throw new WorkspaceReadError("timeout");
    if (error instanceof WorkspaceReadError) throw error;
    throw new WorkspaceReadError("unavailable");
  } finally { clearTimeout(timeout); }
}
