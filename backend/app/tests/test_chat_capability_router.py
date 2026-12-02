from app.services.chat_capability_router import plan_chat_capabilities


def test_routes_join_audit_from_question_with_connection():
    routes = plan_chat_capabilities("Audit this join for fanout and unmatched rows", has_connection=True)
    assert routes == [{
        "capability_id": "join_audit",
        "title": "SQL join audit",
        "status": "selected",
        "reason": "Selected from the request wording and authorized connection context.",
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
