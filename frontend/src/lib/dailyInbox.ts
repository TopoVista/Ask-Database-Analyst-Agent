import type { DailyMetricEntry } from "./api";

export type InboxTone = "review" | "unknown" | "recorded";
export function classifyDailyEntry(entry: DailyMetricEntry, now = Date.now()): { tone: InboxTone; label: string; explanation: string } {
  const attempt = entry.latest_attempt;
  const evidence = entry.latest_substantive;
  if (!entry.latest_ready_version_id) return { tone: "unknown", label: "Capture needed", explanation: "No ready immutable snapshot." };
  if (!attempt) return { tone: "unknown", label: "Not checked", explanation: "No recorded attempt yet." };
  if (!evidence) return { tone: "unknown", label: "Repeated snapshot", explanation: "No substantive result in the bounded recent history." };
  if (attempt.dataset_version_id !== entry.latest_ready_version_id || evidence.dataset_version_id !== entry.latest_ready_version_id) {
    return { tone: "unknown", label: "New evidence pending", explanation: "Latest ready snapshot is not the one evaluated." };
  }
  if (!entry.policy) {
    return evidence.status === "completed"
      ? { tone: "recorded", label: "Observation recorded", explanation: "Routine observation; no threshold rule." }
      : { tone: "unknown", label: "Observation unavailable", explanation: "Execution did not produce a completed observation." };
  }
  const snapshotTime = Date.parse(evidence.snapshot_at ?? "");
  const age = now - snapshotTime;
  if (!Number.isFinite(snapshotTime) || age < 0 || age > entry.policy.max_age_seconds * 1000) {
    return { tone: "unknown", label: "Evidence not fresh", explanation: "The latest retained snapshot is outside the current freshness window." };
  }
  if (evidence.operator !== entry.policy.operator || evidence.threshold !== entry.policy.threshold) {
    return { tone: "unknown", label: "Rule changed or unknown", explanation: "Review a recorded evaluation of the configured level threshold." };
  }
  if (evidence.status !== "completed" || evidence.result === null) {
    return { tone: "unknown", label: "Observation unavailable", explanation: "No completed scalar result." };
  }
  if (evidence.watch_status === "threshold_breached") {
    return { tone: "review", label: "Threshold breached", explanation: "Recorded level rule breach. Investigate the evidence; not a causal conclusion." };
  }
  if (evidence.watch_status === "within_threshold") {
    return { tone: "recorded", label: "Within threshold", explanation: "Recorded evaluation only; no claim that the data is otherwise correct." };
  }
  return { tone: "unknown", label: "Check evidence", explanation: "Missing, stale, failed or unrecognized watch result." };
}
