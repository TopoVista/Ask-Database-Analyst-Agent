import type { QueryHistoryRead, SessionRead } from "@/types/api";

export interface ResumeTranscriptMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  plainText: true;
  scopeOwnerId: string;
  createdAt: string;
  isError?: boolean;
}

/** Reject scope confusion before feeding a saved transcript into live chat. */
export function ownedHistory(session: SessionRead, rows: QueryHistoryRead[]): QueryHistoryRead[] {
  const seen = new Set<string>();
  return rows.filter((row) => {
    if (row.session_id !== session.id || row.user_id !== session.user_id || seen.has(row.id)) return false;
    seen.add(row.id);
    return true;
  });
}

export function resumeTranscript(ownerId: string, session: SessionRead, rows: QueryHistoryRead[]): ResumeTranscriptMessage[] {
  if (!ownerId || !session.id || !session.user_id || !session.connection_id) return [];
  return ownedHistory(session, rows).flatMap((row) => [
    {
      id: row.id + ":question", role: "user" as const, content: row.user_question,
      plainText: true as const, scopeOwnerId: ownerId, createdAt: row.created_at,
    },
    {
      id: row.id + ":answer", role: "assistant" as const,
      content: row.error ? "This saved query failed." : row.final_insight ?? "No completed response was saved.",
      plainText: true as const, scopeOwnerId: ownerId, createdAt: row.created_at,
      isError: Boolean(row.error),
    },
  ]);
}

export function resumeScopeMatches(expected: SessionRead, returned: SessionRead): boolean {
  return expected.id === returned.id && expected.user_id === returned.user_id
    && expected.connection_id === returned.connection_id
    && (expected.project_id ?? null) === (returned.project_id ?? null);
}
