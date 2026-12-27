# Proactive KPI watch — bounded native worker

Create a watch only through the authenticated owner API. Existing observation schedules remain valid and default to no alert policy. A workspace owner can set an explicit metric definition, data source, cadence (5 minutes–30 days), maximum snapshot age, strict numeric threshold, and a draft destination:

    POST /api/v1/metrictrace/observation-schedules
    {
      "workspace_id": "<workspace UUID>",
      "definition_id": "<immutable definition UUID>",
      "source_id": "<workspace data source UUID>",
      "interval_seconds": 300,
      "alert_policy": {
        "operator": "below",
        "threshold": "2300000",
        "max_age_seconds": 3600,
        "destination": "self_email_draft"
      }
    }

Other destinations: `in_app` or `self_calendar_draft`. Rules are absolute threshold checks, not change-point detection or causal attribution. A value equal to the threshold does not breach it. Use a currency/units appropriate to the metric definition. The scheduler uses the latest ready immutable snapshot, the read-only metric executor, and the existing fenced durable observation job. Each evaluation records a single bounded decision; the first completed observation per schedule/version can create a draft. Re-evaluating a previously completed snapshot cannot create a second draft, including when the rule changes; wait for a new snapshot. Old schedules with no rule do not create draft receipts.

Read outcomes through the existing owned `GET /api/v1/metrictrace/observations?workspace_id=...&definition_id=...` endpoint. The `warnings` array includes a structured `proactive_watch` receipt with threshold, observed value, source time, definition/version IDs, hashes, and draft where applicable. A stale/future snapshot, nonfinite/missing value, disabled watch, or duplicate snapshot does not create an actionable draft. No ready snapshot means no observation is queued; the schedule remains enabled and will check again next poll. The delete schedule endpoint disables the watch. An owner can replace the policy at the same POST route; omitting the policy disables draft generation but keeps regular observations scheduled.

## Future UI and delivery

Present one watch form next to the existing metric and source picker, listing threshold/unit, freshness, cadence, and explicit destination. Display the observation receipt under Monitoring history as a neutral evidence card; expose `within_threshold`, `stale_evidence`, `missing_evidence`, `duplicate_snapshot`, `disabled`, and `threshold_breached` rather than treating all receipts as warnings. Show a visible empty state when no immutable snapshot is ready; label email/calendar as drafts, never as sent. Do not request OAuth permissions for this stage.

The owner identity is bound to the persisted policy and draft by internal user UUID. A later provider adapter must separately verify the requester is still a workspace owner, match the provider's verified self-account identity to that owner, require explicit owner opt-in and a bounded destination/cadence, re-read the active rule and receipt before enqueueing a separate idempotent outbox job, and keep private evidence out of provider calls except for approved fields. Provider outage or missing identity must leave the draft available without any external action. Do not use recipient addresses supplied by documents or the LLM. This implementation deliberately does not send messages or create external calendar events, and does not add provider credentials or scopes.

## Release gates

Run the additive migration and tests before deployment. Test PostgreSQL row-lock concurrency, multi-worker retries, old→new schema migration, production worker liveness, and the frontend before claiming production readiness. The current implementation is a native backend product path, not a demo-only endpoint; it uses the same persistent metric observations for normal authenticated workspaces. The deterministic four-cell analysis, lineage and original read-only execution remain untouched.
