from app.agents.pipeline import AgentPipeline


def test_specialist_timeout_reserves_time_for_fallback_and_final_answer(monkeypatch):
    class Settings:
        agent_timeout_seconds = 60
        worker_timeout_seconds = 20

    monkeypatch.setattr("app.agents.pipeline.get_settings", lambda: Settings())
    monkeypatch.setattr("app.agents.pipeline.time.monotonic", lambda: 145.0)

    assert AgentPipeline._remaining_specialist_timeout(100.0) == 3.0


def test_specialist_selection_combines_intent_with_explicit_request_signals():
    specialists = AgentPipeline._select_specialists(
        "Forecast this unusual revenue spike and show a dashboard",
        {"intent": "exploratory"},
    )

    assert "time_series_forecaster" in specialists
    assert "anomaly_advanced" in specialists
    assert "dashboard_expert" in specialists


def test_specialist_selection_adds_causal_analysis_only_for_causal_wording():
    causal = AgentPipeline._select_specialists("Estimate the effect of the campaign", {"intent": "exploratory"})
    ordinary = AgentPipeline._select_specialists("Summarize revenue by region", {"intent": "exploratory"})

    assert "causal_analyst" in causal
    assert "causal_analyst" not in ordinary


def test_numeric_columns_reject_boolean_and_sparse_values():
    rows = [
        {"amount": 1, "flag": True, "sparse": 1},
        {"amount": 2, "flag": False},
        {"amount": 3, "flag": True},
    ]

    assert AgentPipeline._numeric_columns(rows, ["amount", "flag", "sparse"], 3) == ["amount"]


def test_specialist_route_details_distinguish_core_data_and_workspace_roles():
    assert AgentPipeline._specialist_route_details("sql_database_analyst") == (
        "core_pipeline",
        "Question, schema, and bounded query context",
    )
    assert AgentPipeline._specialist_route_details("time_series_forecaster") == (
        "data_eligible",
        "At least 3 numeric values in an ordered result column",
    )
    assert AgentPipeline._specialist_route_details("business_simulator") == (
        "workspace_only",
        "A controlled scenario configured in Simulation",
    )
