/** Presentation only: missing or unrecognized status never implies persistence. */
export function datasetStorageNotice(status: unknown) {
  if (status === "database_backed") return {
    label: "Database-backed storage",
    detail: "Server reports dataset content is stored in its database.",
    tone: "database",
  } as const;
  if (status === "local_only") return {
    label: "Local-only storage",
    detail: "The working file may disappear after a service restart. Keep the original file.",
    tone: "warning",
  } as const;
  return {
    label: "Storage status unavailable",
    detail: "Persistence is unconfirmed. Keep the original file.",
    tone: "unknown",
  } as const;
}
