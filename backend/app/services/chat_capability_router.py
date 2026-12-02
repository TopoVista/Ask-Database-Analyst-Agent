"""Deterministic capability routing for conversational investigations.

The router is deliberately independent of FastAPI and LLMs.  It gives the
chat API an honest, bounded execution plan: regular analytical questions go
to the existing SQL pipeline, while reliability capabilities are selected only
when the wording and available evidence make that safe.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ChatCapabilityRoute:
    capability_id: str
    title: str
    status: str
    reason: str
    requires_confirmation: bool = False


_ROUTES: tuple[tuple[str, str, tuple[str, ...], bool], ...] = (
    ("historical_replay", "Four-way historical replay", ("replay", "historical", "backfill", "definition drift"), False),
    ("dataset_diff", "Dataset difference", ("dataset diff", "schema drift", "compare datasets", "row change"), False),
    ("sql_regression", "SQL regression gate", ("sql regression", "query regression", "candidate sql", "baseline sql"), False),
    ("join_audit", "SQL join audit", ("join audit", "fanout", "duplicate join", "unmatched"), False),
    ("metric_contracts", "Metric contract evaluation", ("contract", "freshness", "null rate", "data quality"), False),
    ("shadow_execution", "Shadow execution", ("shadow", "promote", "deploy gate", "release gate"), True),
    ("lineage", "Metric lineage", ("lineage", "upstream", "downstream", "dependency"), False),
    ("incidents", "Incident evidence", ("incident", "outage", "alert", "spike"), False),
    ("decision_receipts", "Decision receipt verification", ("receipt", "verify decision", "evidence chain", "audit trail"), True),
    ("simulation", "What-if simulation", ("simulate", "what if", "forecast", "scenario"), False),
    ("specialists", "Specialist analysis", ("sentiment", "anomaly", "predict", "forecast", "dashboard"), False),
)


def plan_chat_capabilities(
    question: str,
    *,
    has_connection: bool,
    immutable_version_count: int = 0,
    metric_definition_count: int = 0,
) -> list[dict[str, object]]:
    """Return a compact, explainable tool-routing plan for a chat request.

    A route is not represented as runnable merely because its name appeared in
    the prompt. Historical tools need immutable platform evidence that the
    normal query endpoint does not receive; state-changing tools also need an
    explicit confirmation through their own workspace action.
    """
    normalized = " ".join(question.casefold().split())
    routes: list[ChatCapabilityRoute] = []

    for capability_id, title, triggers, requires_confirmation in _ROUTES:
        if not any(trigger in normalized for trigger in triggers):
            continue
        if not has_connection:
            routes.append(
                ChatCapabilityRoute(
                    capability_id,
                    title,
                    "needs_connection",
                    "Connect an authorized database or attach supporting files before this capability can be evaluated.",
                    requires_confirmation,
                )
            )
        elif requires_confirmation:
            routes.append(
                ChatCapabilityRoute(
                    capability_id,
                    title,
                    "needs_confirmation",
                    "This operation can create durable evidence or affect release state, so chat will not invoke it without an explicit workspace confirmation.",
                    True,
                )
            )
        elif capability_id == "historical_replay" and immutable_version_count >= 2 and metric_definition_count >= 1:
            routes.append(ChatCapabilityRoute(capability_id, title, "ready_for_selection", "Authorized immutable versions and metric definitions are available. Select the exact evidence in Replay Lab before execution."))
        elif capability_id == "dataset_diff" and immutable_version_count >= 2:
            routes.append(ChatCapabilityRoute(capability_id, title, "ready_for_selection", "At least two authorized immutable dataset versions are available. Select the exact pair before execution."))
        elif capability_id in {"metric_contracts", "lineage", "incidents"} and immutable_version_count >= 1:
            routes.append(ChatCapabilityRoute(capability_id, title, "ready_for_selection", "Authorized immutable evidence is available. Chat will not guess the exact version or definition."))
        elif capability_id in {"historical_replay", "dataset_diff", "metric_contracts", "lineage", "incidents"}:
            routes.append(
                ChatCapabilityRoute(
                    capability_id,
                    title,
                    "needs_historical_evidence",
                    "Chat will use this capability when matching immutable source versions and metric definitions are available; it will not guess them from the live connection.",
                )
            )
        else:
            routes.append(
                ChatCapabilityRoute(
                    capability_id,
                    title,
                    "selected",
                    "Selected from the request wording and authorized connection context.",
                )
            )

    if not routes:
        routes.append(
            ChatCapabilityRoute(
                "sql_investigation",
                "SQL investigation",
                "selected" if has_connection else "needs_connection",
                "The standard bounded investigation pipeline is appropriate for this question."
                if has_connection
                else "Connect an authorized database or attach files to begin an investigation.",
            )
        )
    return [asdict(route) for route in routes]
