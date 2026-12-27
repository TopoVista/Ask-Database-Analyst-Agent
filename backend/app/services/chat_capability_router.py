"""Deterministic capability routing for conversational investigations.

The router is deliberately independent of FastAPI and LLMs.  It gives the
chat API an honest, bounded execution plan: regular analytical questions go
to the existing SQL pipeline, while reliability capabilities are selected only
when the wording and available evidence make that safe.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import re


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

# A recommendation is deliberately not an invocation.  The chat caller must
# enable a connected source before its read-only context is fetched, and any
# state-changing connector action remains behind its dedicated confirmation.
_PLUGIN_SIGNALS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("gmail", "Gmail", ("email", "emails", "inbox", "inboxes", "customer message", "customer messages", "customer complaint", "customer complaints")),
    ("gcalendar", "Google Calendar", ("calendar", "calendars", "meeting", "meetings", "launch", "launches", "release", "releases", "deployment", "deployments", "schedule", "schedules")),
    ("gsheets", "Google Sheets", ("spreadsheet", "spreadsheets", "sheet", "sheets", "target", "targets", "budget", "budgets", "forecast", "forecasts")),
    ("gdrive", "Google Drive", ("google drive", "my drive", "our drive", "drive file", "drive files", "from drive", "in drive", "on drive", "pdf", "pdfs", "report", "reports", "document", "documents", "csv file", "csv files")),
    ("slack", "Slack", ("slack", "incident thread", "incident threads", "channel", "channels", "team discussion", "team discussions")),
    ("notion", "Notion", ("notion", "postmortem", "postmortems", "runbook", "runbooks", "metric definition", "metric definitions", "documentation")),
)

_READ_ONLY_CHAT_OPERATIONS: dict[str, tuple[str, str]] = {
    "gmail": ("search_emails", "a bounded email search"),
    "gcalendar": ("list_events", "a bounded event listing"),
    "gsheets": ("list_sheets", "a bounded spreadsheet listing"),
    "gdrive": ("search_files", "a bounded file metadata listing"),
    "slack": ("list_channels", "a bounded channel listing"),
    "notion": ("search_pages", "a bounded page search"),
}



def classify_drive_chat_intent(question: str) -> str | dict[str, str] | None:
    """Recognize explicit Drive-source requests; never infer permission from wording.

    Bounded listing and explicitly quoted file-name searches are supported.
    Contents, cross-source and other operations abstain.
    A bare reference to the Google Drive product is not itself a file request.
    """
    original = " ".join(question.split()).strip("?.!")
    q = original.casefold()
    source = r"(?:(?:my|our|your|the) )?(?:google )?drive"
    explicit = re.search(r"\b(?:my|our|your) (?:google )?drive\b|\b(?:in|on|from) " + source + r"\b|\b(?:google )?drive files?\b", q)
    named = re.search(r"\bgoogle drive\b", q) and re.search(r"\b(?:files?|folders?|documents?|pdfs?|spreadsheets?|reports?|list|search|read|find|show|browse|open|summari[sz]e|upload|download|delete|move)\b", q)
    if not explicit and not named:
        return None
    q = re.sub(r"^please ", "", q)
    q = re.sub(r"(?:,)? please$", "", q).strip()
    listing = (
        r"(?:list|show(?: me)?|display) (?:the |all )?(?:files? (?:in|on|from) " + source + r"|" + source + r" files?)",
        r"(?:what|which) (?:are the )?files? (?:are )?(?:in|on|from) " + source,
        r"(?:what|which) files? (?:do i have|are there) (?:in|on) " + source,
        r"(?:what is|what's) (?:in|on) " + source,
    )
    if any(re.fullmatch(pattern, q) for pattern in listing):
        return "list"
    # The complete request must select only names; trailing directives are not
    # supported. Preserve the user's term casing for the provider.
    original = re.sub(r"^please ", "", original, flags=re.I)
    original = re.sub(r"(?:,)? please$", "", original, flags=re.I).strip()
    search = (
        r'(?:search|find|list|show(?: me)?) ' + source + r' files? (?:named|matching|starting with) "([^"]+)"',
        r'(?:search|look) (?:in )?' + source + r' for "([^"]+)"',
        r'(?:find|show(?: me)?) "([^"]+)" in ' + source,
    )
    for pattern in search:
        match = re.fullmatch(pattern, original, flags=re.I)
        if match:
            term = match.group(1).strip()
            if 1 <= len(term) <= 60 and re.fullmatch(r"[\w .,'()\-]+", term) and any(c.isalnum() for c in term):
                return {"kind": "search", "term": term}
    return "unsupported"


def format_drive_listing(items: list[dict[str, object]], *, search_term: str = "") -> str:
    """Display only bounded provider-returned names, never implied document contents."""
    names = [" ".join(str(item.get("name", "")).split())[:160] for item in items[:5] if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip()]
    if search_term:
        if not names:
            return f'Google Drive returned no displayable names with name prefix "{search_term}" in this bounded search. Other matching names may exist. No file contents or SQL were queried.'
        return f'Google Drive returned these file names with name prefix "{search_term}" (up to five, not a complete inventory):\n' + "\n".join(f"{i}. {name}" for i, name in enumerate(names, 1)) + "\nOnly bounded file metadata was retrieved; no file contents or SQL were queried."
    if not names:
        return "Google Drive returned no displayable file names in this bounded listing. This does not prove your whole Drive is empty. No file contents or SQL were queried."
    return "Google Drive returned these file names (up to five, not a complete inventory):\n" + "\n".join(f"{i}. {name}" for i, name in enumerate(names, 1)) + "\nOnly bounded file metadata was retrieved; no file contents or SQL were queried."


def plan_plugin_recommendations(
    question: str,
    *,
    plugins: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Suggest relevant connector evidence without enabling or querying it.

    ``plugins`` is intentionally reduced to catalog metadata/status before it
    reaches this pure domain function.  Credentials and connector responses
    never influence recommendation selection.
    """
    normalized = " ".join(question.casefold().split())
    by_id = {
        str(plugin.get("id")): plugin
        for plugin in plugins
        if isinstance(plugin.get("id"), str)
    }
    recommendations: list[dict[str, object]] = []
    for plugin_id, title, triggers in _PLUGIN_SIGNALS:
        if not any(re.search(r"(?<!\w)" + re.escape(trigger) + r"(?!\w)", normalized) for trigger in triggers):
            continue
        plugin = by_id.get(plugin_id, {})
        connected = bool(plugin.get("connected"))
        enabled = bool(plugin.get("enabled"))
        if connected and enabled:
            # It is already part of the bounded read-only context request.
            continue
        status = "available_to_enable" if connected else "available_to_connect"
        recommendations.append(
            {
                "plugin_id": plugin_id,
                "title": title,
                "status": status,
                "reason": (
                    f"{title} may provide corroborating evidence for this question. "
                    + (
                        "Enable it in chat to include bounded read-only context."
                        if connected
                        else "Connect it first; MetricTrace will not access it automatically."
                    )
                ),
            }
        )
    return recommendations


def plan_enabled_plugin_sources(
    requested_plugin_ids: list[str],
    *,
    plugins: list[dict[str, object]],
    max_sources: int,
) -> list[dict[str, object]]:
    """Resolve browser-requested sources before any connector is called.

    The request only expresses consent to consider a source.  It cannot make a
    disconnected, unsupported, or write-capable connector eligible.  The
    returned plan intentionally exposes the one existing read-only operation
    the chat may use, rather than describing connector capabilities that chat
    does not invoke.
    """
    by_id = {
        str(plugin.get("id")): plugin
        for plugin in plugins
        if isinstance(plugin.get("id"), str)
    }
    sources: list[dict[str, object]] = []
    seen: set[str] = set()

    for plugin_id in requested_plugin_ids:
        if not isinstance(plugin_id, str) or plugin_id in seen:
            continue
        seen.add(plugin_id)
        plugin = by_id.get(plugin_id)
        title = str(plugin.get("name", plugin_id)) if plugin else plugin_id
        if len(sources) >= max_sources:
            sources.append({
                "plugin_id": plugin_id,
                "title": title,
                "status": "excluded_by_limit",
                "reason": f"Chat considers at most {max_sources} external sources per investigation; this source was not queried.",
            })
        elif plugin is None or plugin_id not in _READ_ONLY_CHAT_OPERATIONS:
            sources.append({
                "plugin_id": plugin_id,
                "title": title,
                "status": "unsupported",
                "reason": "This source has no supported read-only chat operation and was not queried.",
            })
        elif not bool(plugin.get("connected")):
            setup_reason = "OAuth is not configured for this MetricTrace instance." if plugin.get("oauth_configured") is False else "The source is not connected for this user."
            sources.append({
                "plugin_id": plugin_id,
                "title": title,
                "status": "not_connected",
                "reason": f"{setup_reason} It was not queried.",
            })
        elif (
            not isinstance(plugin.get("capabilities"), list)
            or _READ_ONLY_CHAT_OPERATIONS[plugin_id][0] not in plugin["capabilities"]
        ):
            sources.append({
                "plugin_id": plugin_id,
                "title": title,
                "status": "unsupported",
                "reason": "The connected source does not advertise the required read-only operation and was not queried.",
            })
        else:
            operation, description = _READ_ONLY_CHAT_OPERATIONS[plugin_id]
            sources.append({
                "plugin_id": plugin_id,
                "title": title,
                "status": "eligible_read_only",
                "operation": operation,
                "reason": f"Chat may use {description}; no write action or document content retrieval is authorized.",
            })

    return sources


def build_bounded_analysis_plan(
    *,
    has_connection: bool,
    routes: list[dict[str, object]],
    sources: list[dict[str, object]],
    max_sources: int,
    max_items_per_source: int,
) -> dict[str, object]:
    """Describe exactly what this chat request can inspect before execution."""
    tools = [
        {
            "tool_id": "schema_inspection",
            "status": "eligible_read_only" if has_connection else "unavailable",
            "reason": "The selected database schema can be inspected without modifying it." if has_connection else "No authorized database connection is available.",
        },
        {
            "tool_id": "bounded_sql_investigation",
            "status": "eligible_read_only" if has_connection else "unavailable",
            "reason": "Validated SELECT-only queries are bounded by the server limits." if has_connection else "No authorized database connection is available.",
        },
        {
            "tool_id": "specialist_analysis",
            "status": "conditional" if has_connection else "unavailable",
            "reason": "A specialist runs only after a successful bounded query returns the required result shape." if has_connection else "A readable query result is required before specialists can be considered.",
        },
    ]
    missing_evidence = [source["reason"] for source in sources if source.get("status") != "eligible_read_only"]
    missing_evidence.extend(
        route["reason"]
        for route in routes
        if route.get("status") in {"needs_connection", "needs_historical_evidence", "needs_evidence_selection", "needs_confirmation", "workspace_only"}
    )
    return {
        "mode": "read_only",
        "tools": tools,
        "sources": sources,
        "limits": {"max_external_sources": max_sources, "max_items_per_source": max_items_per_source},
        "missing_evidence": list(dict.fromkeys(missing_evidence)),
    }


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
        elif capability_id in {"dataset_diff", "metric_contracts", "lineage", "incidents"} and immutable_version_count >= 1:
            routes.append(ChatCapabilityRoute(capability_id, title, "workspace_only", "Authorized immutable evidence is available, but this chat route does not execute the capability. Select the exact evidence in its dedicated workspace."))
        elif capability_id in {"historical_replay", "dataset_diff", "metric_contracts", "lineage", "incidents"}:
            routes.append(
                ChatCapabilityRoute(
                    capability_id,
                    title,
                    "needs_historical_evidence",
                    "Chat will use this capability when matching immutable source versions and metric definitions are available; it will not guess them from the live connection.",
                )
            )
        elif capability_id == "specialists":
            routes.append(
                ChatCapabilityRoute(
                    capability_id,
                    title,
                    "conditional_on_query_results",
                    "Chat can consider a specialist only after a bounded read-only query returns the required result shape.",
                )
            )
        else:
            routes.append(
                ChatCapabilityRoute(
                    capability_id,
                    title,
                    "workspace_only",
                    "This capability is not executed by the chat route. Use its dedicated workspace to select evidence and authorize any required action.",
                    requires_confirmation,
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


def resolve_chat_capabilities(
    question: str,
    *,
    connection_id: str,
    replay_options: dict[str, list[dict[str, str]]],
) -> list[dict[str, object]]:
    """Resolve conversational capability routes against authorized evidence.

    The generic planner intentionally knows nothing about a tenant's catalog.
    This adapter is still deterministic and framework-independent, but adds
    only evidence that belongs to the selected connection.  A replay is
    proposed only when its exact source, version pair, metric, and definition
    pair are unambiguous.  It never submits a durable replay job itself.
    """
    selected_connection_id = str(connection_id)
    versions = [
        version
        for version in replay_options.get("dataset_versions", [])
        if version.get("connection_id") == selected_connection_id
    ]
    definitions = list(replay_options.get("metric_definitions", []))
    routes = plan_chat_capabilities(
        question,
        has_connection=True,
        immutable_version_count=len(versions),
        metric_definition_count=len(definitions),
    )

    grouped_versions: dict[str, list[dict[str, str]]] = {}
    for version in versions:
        grouped_versions.setdefault(version["source_id"], []).append(version)
    viable_sources = [
        sorted(source_versions, key=lambda item: item["captured_at"])
        for source_versions in grouped_versions.values()
        if len(source_versions) >= 2
    ]

    grouped_definitions: dict[str, list[dict[str, str]]] = {}
    for definition in definitions:
        grouped_definitions.setdefault(definition["metric_id"], []).append(definition)
    viable_metrics = [
        sorted(metric_definitions, key=lambda item: int(item["version"]))
        for metric_definitions in grouped_definitions.values()
        if len(metric_definitions) >= 2
    ]

    for route in routes:
        if route["capability_id"] != "historical_replay":
            continue
        if (len(viable_sources) != 1 or len(viable_metrics) != 1
            or len(viable_sources[0]) != 2 or len(viable_metrics[0]) != 2):
            route["status"] = "needs_evidence_selection"
            route["reason"] = (
                "Historical replay requires exactly one authorized source with two "
                "immutable versions and one metric with two definitions for the "
                "selected connection. Chat will not guess among alternatives, including "
                "which pair to use when more versions are available."
            )
            continue

        source_versions = viable_sources[0]
        metric_definitions = viable_metrics[0]
        old_version, new_version = source_versions[-2:]
        old_definition, new_definition = metric_definitions[-2:]
        route["status"] = "ready_for_confirmation"
        route["reason"] = (
            "Resolved an exact, connection-scoped replay candidate from immutable "
            "evidence. Confirm before creating the durable replay job."
        )
        route["requires_confirmation"] = True
        route["resolved_inputs"] = {
            "source_id": old_version["source_id"],
            "source_name": old_version["source_name"],
            "old_version_id": old_version["id"],
            "new_version_id": new_version["id"],
            "old_definition_id": old_definition["id"],
            "new_definition_id": new_definition["id"],
            "metric_id": old_definition["metric_id"],
            "metric_name": old_definition["metric_name"],
        }

    return routes

