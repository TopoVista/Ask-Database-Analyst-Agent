import {WorkspaceReadError} from "./workspaceRead.mjs";

/** Safe user-facing presentation of read failures; independent of transport. */
export function workspaceReadMessage(error, subject = "Workspace") {
  if (error instanceof WorkspaceReadError) {
    if (error.status === 401) return `${subject}: session authentication was rejected (401). Sign in again before retrying. Private data is hidden.`;
    if (error.status === 403) return `${subject}: access denied (403). Private data is hidden.`;
    if (error.kind === "timeout") return `${subject}: the request timed out. The service may still be starting. Access and contents remain unknown; retry the read.`;
    if (error.status === 408 || error.status === 429 || (error.status !== null && error.status >= 500)) return `${subject}: service unavailable (HTTP ${error.status}). It may still be starting. Access and contents remain unknown; retry the read.`;
  }
  return `${subject}: could not be loaded. Access and contents remain unknown; retry the read.`;
}
