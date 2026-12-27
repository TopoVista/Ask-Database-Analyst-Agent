from app.services.chat_capability_router import (
    build_bounded_analysis_plan,
    plan_enabled_plugin_sources,
    plan_chat_capabilities,
    plan_plugin_recommendations,
    resolve_chat_capabilities,
)


def test_routes_join_audit_to_its_workspace_instead_of_claiming_chat_execution():
    routes = plan_chat_capabilities("Audit this join for fanout and unmatched rows", has_connection=True)
    assert routes == [{
        "capability_id": "join_audit",
        "title": "SQL join audit",
        "status": "workspace_only",
        "reason": "This capability is not executed by the chat route. Use its dedicated workspace to select evidence and authorize any required action.",
        "requires_confirmation": False,
    }]


def test_replay_is_not_marked_runnable_without_immutable_evidence():
    routes = plan_chat_capabilities("Run a historical replay for this metric", has_connection=True)
    assert routes[0]["capability_id"] == "historical_replay"
    assert routes[0]["status"] == "needs_historical_evidence"


def test_replay_is_ready_only_when_exact_evidence_categories_exist():
    routes = plan_chat_capabilities("Run a historical replay", has_connection=True, immutable_version_count=2, metric_definition_count=1)
    assert routes[0]["status"] == "ready_for_selection"


def test_state_changing_routes_require_confirmation():
    routes = plan_chat_capabilities("Promote this metric after a shadow release gate", has_connection=True)
    assert routes[0]["capability_id"] == "shadow_execution"
    assert routes[0]["status"] == "needs_confirmation"
    assert routes[0]["requires_confirmation"] is True


def test_default_route_is_connection_safe():
    routes = plan_chat_capabilities("What caused the revenue change?", has_connection=False)
    assert routes[0]["capability_id"] == "sql_investigation"
    assert routes[0]["status"] == "needs_connection"


def test_resolver_selects_only_unambiguous_connection_scoped_replay_evidence():
    routes = resolve_chat_capabilities(
        "Run a historical replay",
        connection_id="connection-a",
        replay_options={
            "dataset_versions": [
                {"id": "v1", "source_id": "source-a", "source_name": "Orders", "connection_id": "connection-a", "captured_at": "2026-01-01T00:00:00+00:00", "content_hash": "old"},
                {"id": "v2", "source_id": "source-a", "source_name": "Orders", "connection_id": "connection-a", "captured_at": "2026-01-02T00:00:00+00:00", "content_hash": "new"},
                {"id": "other", "source_id": "source-b", "source_name": "Other", "connection_id": "connection-b", "captured_at": "2026-01-03T00:00:00+00:00", "content_hash": "other"},
            ],
            "metric_definitions": [
                {"id": "d1", "metric_id": "metric-a", "metric_name": "Revenue", "version": "1", "sql_hash": "old"},
                {"id": "d2", "metric_id": "metric-a", "metric_name": "Revenue", "version": "2", "sql_hash": "new"},
            ],
        },
    )

    route = routes[0]
    assert route["status"] == "ready_for_confirmation"
    assert route["requires_confirmation"] is True
    assert route["resolved_inputs"] == {
        "source_id": "source-a",
        "source_name": "Orders",
        "old_version_id": "v1",
        "new_version_id": "v2",
        "old_definition_id": "d1",
        "new_definition_id": "d2",
        "metric_id": "metric-a",
        "metric_name": "Revenue",
    }


def test_resolver_refuses_to_choose_between_multiple_replay_sources():
    routes = resolve_chat_capabilities(
        "Run a historical replay",
        connection_id="connection-a",
        replay_options={
            "dataset_versions": [
                {"id": f"v{index}", "source_id": source_id, "source_name": source_id, "connection_id": "connection-a", "captured_at": f"2026-01-0{index}T00:00:00+00:00", "content_hash": f"h{index}"}
                for source_id, index in (("source-a", 1), ("source-a", 2), ("source-b", 3), ("source-b", 4))
            ],
            "metric_definitions": [
                {"id": "d1", "metric_id": "metric-a", "metric_name": "Revenue", "version": "1", "sql_hash": "old"},
                {"id": "d2", "metric_id": "metric-a", "metric_name": "Revenue", "version": "2", "sql_hash": "new"},
            ],
        },
    )

    assert routes[0]["status"] == "needs_evidence_selection"
    assert "will not guess" in routes[0]["reason"]


def test_plugin_recommendation_is_advisory_for_a_connected_but_disabled_source():
    recommendations = plan_plugin_recommendations(
        "Correlate this revenue change with launches on our calendar",
        plugins=[{"id": "gcalendar", "connected": True, "enabled": False}],
    )

    assert recommendations == [{
        "plugin_id": "gcalendar",
        "title": "Google Calendar",
        "status": "available_to_enable",
        "reason": "Google Calendar may provide corroborating evidence for this question. Enable it in chat to include bounded read-only context.",
    }]


def test_plugin_recommendation_never_repeats_an_enabled_source():
    recommendations = plan_plugin_recommendations(
        "Search the incident Slack channel for context",
        plugins=[{"id": "slack", "connected": True, "enabled": True}],
    )

    assert recommendations == []



def test_resolver_refuses_to_guess_a_pair_with_three_or_more_versions():
    versions = [
        {"id": f"v{i}", "source_id": "source-a", "source_name": "Orders", "connection_id": "connection-a", "captured_at": f"2026-01-0{i}T00:00:00Z", "content_hash": f"h{i}"}
        for i in range(1, 4)
    ]
    definitions = [
        {"id": f"d{i}", "metric_id": "metric-a", "metric_name": "Revenue", "version": str(i), "sql_hash": f"s{i}"}
        for i in range(1, 4)
    ]
    for version_count, definition_count in ((3, 2), (2, 3), (3, 3)):
        route = resolve_chat_capabilities(
            "Run a historical replay for revenue",
            connection_id="connection-a",
            replay_options={"dataset_versions": versions[:version_count], "metric_definitions": definitions[:definition_count]},
        )[0]
        assert route["status"] == "needs_evidence_selection"
        assert "resolved_inputs" not in route
        assert "which pair" in route["reason"]

def test_plugin_recommendations_do_not_treat_word_fragments_as_source_requests():
    for question in (
        "What drives revenue growth?",
        "Which factors drive our gross margin?",
        "Which driver categories explain margin?",
        "How does recalendarization affect unit economics?",
        "What is the targeting efficiency?",
        "Summarize the multi-channelized attribution column.",
    ):
        assert plan_plugin_recommendations(question, plugins=[]) == []


def test_plugin_recommendations_recognize_explicit_sources_plural_and_punctuation():
    cases = {
        "Compare launch dates from calendars and deployments.": {"gcalendar"},
        "Review Google Drive PDFs, please.": {"gdrive"},
        "Find the customer complaints in our inboxes.": {"gmail"},
        "Forecasts and budgets are stored in spreadsheets.": {"gsheets"},
        "Look at Slack incident threads.": {"slack"},
        "Compare the runbooks and postmortems.": {"notion"},
        "Find the CSV files in our Drive.": {"gdrive"},
    }
    for question, expected in cases.items():
        assert {x["plugin_id"] for x in plan_plugin_recommendations(question, plugins=[])} == expected


def test_source_plan_rejects_a_client_enabled_but_disconnected_connector():
    sources = plan_enabled_plugin_sources(
        ["gdrive", "slack", "unknown"],
        plugins=[
            {"id": "gdrive", "name": "Google Drive", "connected": False, "oauth_configured": False},
            {"id": "slack", "name": "Slack", "connected": True, "capabilities": ["list_channels"]},
        ],
        max_sources=6,
    )

    assert sources == [
        {
            "plugin_id": "gdrive",
            "title": "Google Drive",
            "status": "not_connected",
            "reason": "OAuth is not configured for this MetricTrace instance. It was not queried.",
        },
        {
            "plugin_id": "slack",
            "title": "Slack",
            "status": "eligible_read_only",
            "operation": "list_channels",
            "reason": "Chat may use a bounded channel listing; no write action or document content retrieval is authorized.",
        },
        {
            "plugin_id": "unknown",
            "title": "unknown",
            "status": "unsupported",
            "reason": "This source has no supported read-only chat operation and was not queried.",
        },
    ]


def test_bounded_analysis_plan_makes_unavailable_evidence_visible():
    plan = build_bounded_analysis_plan(
        has_connection=True,
        routes=plan_chat_capabilities("Run a historical replay", has_connection=True),
        sources=[{"plugin_id": "gdrive", "status": "not_connected", "reason": "The source is not connected for this user. It was not queried."}],
        max_sources=6,
        max_items_per_source=3,
    )

    assert plan["mode"] == "read_only"
    assert plan["tools"][0]["status"] == "eligible_read_only"
    assert plan["limits"] == {"max_external_sources": 6, "max_items_per_source": 3}
    assert plan["missing_evidence"] == [
        "The source is not connected for this user. It was not queried.",
        "Chat will use this capability when matching immutable source versions and metric definitions are available; it will not guess them from the live connection.",
    ]


def test_capability_must_be_advertised_by_connected_catalog():
    source = plan_enabled_plugin_sources(["slack"], plugins=[{"id":"slack","connected":True,"capabilities":["post_message"]}],max_sources=6)[0]
    assert source["status"] == "unsupported"
    assert "not queried" in source["reason"]
