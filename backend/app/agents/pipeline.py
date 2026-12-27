from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any, AsyncGenerator

import structlog

from app.agents.chart_recommender_agent import ChartRecommenderAgent
from app.agents.hypothesis_agent import HypothesisAgent
from app.agents.insight_agent import InsightAgent
from app.agents.intent_agent import IntentAgent
from app.agents.planner_agent import PlannerAgent
from app.agents.result_analyzer_agent import ResultAnalyzerAgent
from app.agents.sql_generator_agent import SQLGeneratorAgent
from app.core.artifacts import default_artifact_store
from app.memory.session_memory import SessionMemory
from app.memory.vector_memory import VectorMemory
from app.services.llm_service import LLMService
from app.services.redaction import mask_pii_in_query_results
from app.tools.grounded_sql import evidence_narrative
from app.services.worker_client import (
    SpecialistWorkerClient,
    WorkerUnavailableError,
    specialist_worker_url,
)
from app.config import get_settings
from app.specialists import get_specialists_for_intent, specialist_registry
from app.tools.anomaly_detector import AnomalyDetector
from app.tools.schema_inspector import SchemaInspector
from app.tools.sql_executor import SQLExecutor

logger = structlog.get_logger()

_CORE_PIPELINE_SPECIALISTS = frozenset(
    {
        "intent_classifier",
        "planner",
        "sql_database_analyst",
        "exploratory_data_analyst",
        "hypothesis_generator",
        "insight_synthesizer",
        "anomaly_detector",
    }
)
_DATA_ELIGIBLE_SPECIALISTS = frozenset(
    {
        "anomaly_advanced",
        "nlp_text_analyst",
        "time_series_forecaster",
        "ml_scientist",
        "causal_analyst",
        "dashboard_expert",
    }
)
_SPECIALIST_INPUT_REQUIREMENTS = {
    "time_series_forecaster": "At least 3 numeric values in an ordered result column",
    "anomaly_advanced": "Rows with at least one numeric result column",
    "nlp_text_analyst": "A text result column with non-empty values",
    "ml_scientist": "A numeric target and at least one numeric feature",
    "causal_analyst": "Two numeric columns for treatment and outcome",
    "dashboard_expert": "At least one successful query result",
    "business_simulator": "A controlled scenario configured in Simulation",
}
_SPECIALIST_FINALIZATION_RESERVE_SECONDS = 12.0


class AgentPipeline:
    def __init__(self):
        self.llm = LLMService()
        self.intent_agent = IntentAgent(self.llm)
        self.planner = PlannerAgent(self.llm)
        self.sql_gen = SQLGeneratorAgent(self.llm)
        self.result_analyzer = ResultAnalyzerAgent(self.llm)
        self.chart_recommender = ChartRecommenderAgent(self.llm)
        self.hypothesis_agent = HypothesisAgent(self.llm)
        self.insight_agent = InsightAgent(self.llm)
        self.executor = SQLExecutor()
        self.schema_inspector = SchemaInspector()

    async def _invoke_specialist(
        self,
        specialist_id: str,
        skill: str,
        params: dict[str, Any],
        local_fallback: Callable[[], Awaitable[Any]],
        timeout_seconds: float,
    ) -> tuple[Any, str]:
        """Run a selected specialist remotely when assigned, then safely fall back.

        The route is fixed by server configuration, never by the browser or an
        LLM. A transient free-tier worker wake-up must not make a read-only
        investigation unusable, so the same bounded deterministic method is
        executed locally when the optional worker cannot respond.
        """
        remote_url = specialist_worker_url(specialist_id)
        if remote_url:
            try:
                return (
                    await SpecialistWorkerClient(remote_url).invoke(
                        specialist_id,
                        skill,
                        params,
                        timeout_seconds=timeout_seconds,
                    ),
                    "isolated_worker",
                )
            except WorkerUnavailableError:
                logger.warning("specialist_worker_fallback", specialist_id=specialist_id)
        return await local_fallback(), "local_fallback"

    @staticmethod
    def _remaining_specialist_timeout(started_at: float) -> float:
        """Reserve time for local fallback and the final evidence-backed answer.

        Render free-tier workers can be asleep.  Every individual worker call
        may be healthy eventually, but serial cold starts must not consume the
        full chat deadline and prevent a deterministic local result.
        """
        settings = get_settings()
        remaining = (
            settings.agent_timeout_seconds
            - (time.monotonic() - started_at)
            - _SPECIALIST_FINALIZATION_RESERVE_SECONDS
        )
        return max(1.0, min(settings.worker_timeout_seconds, remaining))

    @staticmethod
    def _numeric_values(rows: list[dict], column: str) -> list[float]:
        values: list[float] = []
        for row in rows:
            try:
                value = row[column]
                if isinstance(value, bool):
                    continue
                values.append(float(value))
            except (KeyError, TypeError, ValueError):
                continue
        return values

    @classmethod
    def _numeric_columns(cls, rows: list[dict], columns: list[str], limit: int) -> list[str]:
        candidates: list[str] = []
        for column in columns[:limit]:
            if len(cls._numeric_values(rows, column)) >= 3:
                candidates.append(column)
        return candidates

    @staticmethod
    def _select_specialists(question: str, intent: dict[str, Any]) -> list[str]:
        """Combine classified intent with narrow, explainable request signals."""
        selected = set(get_specialists_for_intent(str(intent.get("intent", "exploratory"))))
        normalized = " ".join(question.casefold().split())
        if any(signal in normalized for signal in ("forecast", "trend", "seasonality", "time series")):
            selected.add("time_series_forecaster")
        if any(signal in normalized for signal in ("anomaly", "outlier", "unusual", "spike")):
            selected.add("anomaly_advanced")
        if any(signal in normalized for signal in ("sentiment", "feedback", "comment", "review text")):
            selected.add("nlp_text_analyst")
        if any(signal in normalized for signal in ("predict", "prediction", "model", "driver")):
            selected.add("ml_scientist")
        if any(signal in normalized for signal in ("causal", "cause", "effect", "impact")):
            selected.add("causal_analyst")
        if any(signal in normalized for signal in ("dashboard", "visualize", "visualisation", "chart")):
            selected.add("dashboard_expert")
        # Registry order makes the streamed plan stable and readable.
        return [spec.id for spec in specialist_registry.list(available_only=False) if spec.id in selected]

    @staticmethod
    def _specialist_route_details(specialist_id: str) -> tuple[str, str]:
        """Describe how a routed role participates without implying execution."""
        if specialist_id in _CORE_PIPELINE_SPECIALISTS:
            return "core_pipeline", "Question, schema, and bounded query context"
        if specialist_id in _DATA_ELIGIBLE_SPECIALISTS:
            return "data_eligible", _SPECIALIST_INPUT_REQUIREMENTS[specialist_id]
        return "workspace_only", _SPECIALIST_INPUT_REQUIREMENTS.get(
            specialist_id,
            "Open the dedicated workspace to supply its required evidence",
        )

    async def run(
        self,
        user_question: str,
        connection_string: str,
        session_id: str,
        user_id: str,
        connection_id: str | None = None,
    ) -> AsyncGenerator[dict, None]:
        start_time = time.monotonic()
        yield {"type": "step", "data": {"step": "schema_inspection", "message": "Reading database schema..."}}
        schema = await self.schema_inspector.get_schema(connection_string)
        schema_str = self.schema_inspector.to_prompt_string(schema)

        memory = SessionMemory(session_id)
        history = await memory.get_history()
        vector_memory = VectorMemory(user_id)
        similar_past = await vector_memory.search_similar(user_question, limit=3)

        yield {"type": "step", "data": {"step": "intent_classification", "message": "Understanding your question..."}}
        intent = await self.intent_agent.run(user_question, schema_str)
        if not isinstance(intent, dict):
            logger.warning("invalid_intent_agent_result")
            intent = {"intent": "exploratory", "confidence": 0.0, "entities": {}}
        yield {"type": "intent", "data": intent}

        # Intent-based routing — look up which specialists handle this intent.
        specialist_ids = self._select_specialists(user_question, intent)
        specialists_info = []
        for spec_id in specialist_ids:
            spec = specialist_registry.metadata(spec_id)
            if spec is not None:
                route_mode, input_requirement = self._specialist_route_details(spec_id)
                specialists_info.append({
                    "id": spec_id,
                    "name": spec.name,
                    "capabilities": spec.capabilities,
                    "available": spec.available,
                    "route_mode": route_mode,
                    "input_requirement": input_requirement,
                })
        yield {
            "type": "specialist_routing",
            "data": {
                "intent": intent.get("intent"),
                "specialists": specialists_info,
            },
        }

        yield {"type": "step", "data": {"step": "task_planning", "message": "Breaking down into sub-questions..."}}
        plan = await self.planner.run(user_question, intent, schema_str, history)
        if not isinstance(plan, dict):
            logger.warning("invalid_planner_result")
            plan = {}
        raw_tasks = plan.get("tasks")
        if not isinstance(raw_tasks, list):
            raw_tasks = []
        tasks = [
            {**task, "id": str(task.get("id") or f"T{index}"), "description": str(task["description"])}
            for index, task in enumerate(raw_tasks, start=1)
            if isinstance(task, dict) and isinstance(task.get("description"), str) and task["description"].strip()
        ]
        if not tasks:
            tasks = [{"id": "T1", "description": "Summarize the available data for the question."}]
        plan["tasks"] = tasks
        yield {"type": "plan", "data": plan}

        query_results = []
        settings = get_settings()
        tasks = tasks[: settings.agent_max_iterations]
        if len(plan["tasks"]) > len(tasks):
            logger.warning("agent_plan_truncated", requested_tasks=len(plan["tasks"]), max_tasks=settings.agent_max_iterations)
        for task in tasks:
            yield {
                "type": "step",
                "data": {"step": "sql_generation", "message": f"Generating query: {task['description'][:60]}..."},
            }
            sql_result = await self.sql_gen.run({**task, "question": user_question, "inspected_schema": schema}, schema_str, query_results)
            if not isinstance(sql_result, dict):
                sql_result = {"sql": None, "task_description": task["description"]}
            sql = sql_result.get("sql")
            result = None
            execution_attempted = False
            for attempt in range(min(3, settings.agent_max_iterations)):
                if sql is None:
                    result = {
                        **sql_result,
                        "task_id": task["id"],
                        "success": False,
                        "rows": [],
                        "columns": [],
                        "row_count": 0,
                        "error": sql_result.get("generation_error") or (
                            "Unable to produce a valid data-backed query for this step. "
                            "Please clarify the question or verify the table/column names."
                        ),
                    }
                    break
                execution_attempted = True
                exec_result = await self.executor.execute(connection_string, sql)
                if exec_result["success"]:
                    result = {**sql_result, "sql": sql, "task_id": task["id"], **exec_result}
                    if result.get("columns") and result.get("rows"):
                        result["chart_spec"] = await self.chart_recommender.run(
                            result["columns"],
                            result["rows"],
                            task_description=result.get("task_description"),
                        )
                    break
                if sql_result.get("generation_mode") == "deterministic":
                    result = {**sql_result, **exec_result, "task_id": task["id"]}
                    break
                if attempt < min(3, settings.agent_max_iterations) - 1:
                    yield {
                        "type": "step",
                        "data": {"step": "sql_correction", "message": f"Correcting SQL error (attempt {attempt + 2})..."},
                    }
                    sql = await self.sql_gen.fix_sql(sql, exec_result["error"], schema_str, schema)
                else:
                    result = {**sql_result, "sql": sql, "task_id": task["id"], "success": False, "rows": [], "columns": [], "row_count": 0, "error": exec_result["error"]}
            result["execution_attempted"] = execution_attempted
            yield {
                "type": "query_result",
                "data": {
                    "task_id": task["id"],
                    "task_description": task["description"],
                    "sql": result.get("sql"),
                    "rows": result.get("rows", [])[:5],
                    "columns": result.get("columns", []),
                    "chart_spec": result.get("chart_spec"),
                    "success": result.get("success"),
                    "row_count": result.get("row_count", 0),
                    "error": result.get("error"),
                    "generation_mode": result.get("generation_mode"),
                    "generation_scope": result.get("generation_scope"),
                    "execution_attempted": result.get("execution_attempted", False),
                },
            }
            query_results.append(result)

        yield {"type": "step", "data": {"step": "result_analysis", "message": "Analyzing patterns and anomalies..."}}
        if any(result.get("success") and result.get("rows") for result in query_results):
            analysis = await self.result_analyzer.run(query_results)
        else:
            analysis = {"summary": "No returned database data was available for analysis.",
                        "trends": [], "anomalies": [], "key_findings": [],
                        "needs_deeper_investigation": [], "statistical_anomalies": []}
        yield {"type": "analysis", "data": analysis}

        # ── Specialist routing ───────────────────────────────────────────────
        # The intent plan determines eligibility. Result shape then decides
        # whether an eligible specialist receives a bounded, meaningful input.
        # Run at most three distinct specialists per request on the 512 MB tier.
        specialist_results: list[dict] = []
        selected_specialists = set(specialist_ids)
        invoked_specialists: set[str] = set()

        def can_invoke(specialist_id: str) -> bool:
            return specialist_id in selected_specialists and specialist_id not in invoked_specialists and len(invoked_specialists) < 3

        def record(specialist_id: str, result: Any, **metadata: Any) -> dict[str, Any]:
            invoked_specialists.add(specialist_id)
            item = {"specialist": specialist_id, "result": result, **metadata}
            specialist_results.append(item)
            return item

        for query_result in query_results:
            if not query_result.get("success") or not query_result.get("rows"):
                continue
            rows = query_result["rows"][: settings.max_specialist_rows]
            columns = query_result.get("columns", [])[: settings.max_specialist_columns]
            numeric_columns = self._numeric_columns(rows, columns, settings.max_specialist_columns)

            if can_invoke("time_series_forecaster"):
                from app.specialists.timeseries_specialist import TimeSeriesSpecialist

                for column in numeric_columns:
                    values = self._numeric_values(rows, column)
                    if len(values) < 3:
                        continue
                    yield {"type": "step", "data": {"step": "specialist_timeseries", "message": f"Trend and forecast analysis on '{column}'..."}}
                    value, execution_mode = await self._invoke_specialist(
                        "time_series_forecaster",
                        "full_analysis",
                        {"values": values, "column_name": column},
                        lambda: TimeSeriesSpecialist().full_analysis(values, column_name=column),
                        self._remaining_specialist_timeout(start_time),
                    )
                    item = record("time_series_forecaster", value, column=column, execution_mode=execution_mode)
                    yield {"type": "specialist_result", "data": item}
                    break

            if can_invoke("anomaly_advanced") and numeric_columns:
                from app.specialists.anomaly_specialist import AnomalySpecialist

                yield {"type": "step", "data": {"step": "specialist_anomaly", "message": "Running advanced anomaly detection..."}}
                value, execution_mode = await self._invoke_specialist(
                    "anomaly_advanced",
                    "detect_anomalies",
                    {"data": rows, "columns": numeric_columns},
                    lambda: AnomalySpecialist().detect_anomalies(rows, columns=numeric_columns),
                    self._remaining_specialist_timeout(start_time),
                )
                item = record("anomaly_advanced", value, columns=numeric_columns, execution_mode=execution_mode)
                yield {"type": "specialist_result", "data": item}

            if can_invoke("nlp_text_analyst"):
                from app.specialists.nlp_specialist import NLPSpecialist

                for column in columns:
                    values = [str(row[column]) for row in rows if isinstance(row.get(column), str) and len(row[column]) > 10]
                    if len(values) < 2:
                        continue
                    yield {"type": "step", "data": {"step": "specialist_nlp", "message": f"Analyzing text evidence in '{column}'..."}}
                    value, execution_mode = await self._invoke_specialist(
                        "nlp_text_analyst",
                        "analyze_column",
                        {"values": values, "column_name": column},
                        lambda: NLPSpecialist().analyze_column(values, column_name=column),
                        self._remaining_specialist_timeout(start_time),
                    )
                    item = record("nlp_text_analyst", value, column=column, execution_mode=execution_mode)
                    yield {"type": "specialist_result", "data": item}
                    break

            if can_invoke("ml_scientist") and len(numeric_columns) >= 2:
                from app.specialists.ml_specialist import MLSpecialist

                target, features = numeric_columns[-1], numeric_columns[: min(3, len(numeric_columns) - 1)]
                yield {"type": "step", "data": {"step": "specialist_ml", "message": f"Modeling '{target}' from {', '.join(features)}..."}}
                value, execution_mode = await self._invoke_specialist(
                    "ml_scientist",
                    "train_model",
                    {"data": rows, "target": target, "features": features},
                    lambda: MLSpecialist().train_model(rows, target=target, features=features),
                    self._remaining_specialist_timeout(start_time),
                )
                item = record("ml_scientist", value, target=target, features=features, execution_mode=execution_mode)
                yield {"type": "specialist_result", "data": item}

            if can_invoke("causal_analyst") and len(numeric_columns) >= 2:
                from app.specialists.causal_specialist import CausalSpecialist

                binary_columns = [
                    column for column in numeric_columns
                    if set(self._numeric_values(rows, column)) <= {0.0, 1.0}
                ]
                if binary_columns:
                    treatment = binary_columns[0]
                    outcome = next(column for column in numeric_columns if column != treatment)
                    yield {"type": "step", "data": {"step": "specialist_causal", "message": f"Estimating the bounded association of '{treatment}' with '{outcome}'..."}}
                    value, execution_mode = await self._invoke_specialist(
                        "causal_analyst",
                        "estimate_causal_effect",
                        {"data": rows, "treatment": treatment, "outcome": outcome, "confounders": []},
                        lambda: CausalSpecialist().estimate_causal_effect(rows, treatment=treatment, outcome=outcome, confounders=[]),
                        self._remaining_specialist_timeout(start_time),
                    )
                    item = record("causal_analyst", value, treatment=treatment, outcome=outcome, execution_mode=execution_mode)
                    yield {"type": "specialist_result", "data": item}

            if len(invoked_specialists) >= 3:
                break

        if can_invoke("dashboard_expert"):
            from app.specialists.dashboard_specialist import DashboardSpecialist

            yield {"type": "step", "data": {"step": "specialist_dashboard", "message": "Assembling an evidence-backed dashboard..."}}
            value, execution_mode = await self._invoke_specialist(
                "dashboard_expert",
                "assemble_dashboard",
                {"query_results": query_results},
                lambda: DashboardSpecialist().assemble_dashboard(query_results),
                self._remaining_specialist_timeout(start_time),
            )
            item = record("dashboard_expert", value, execution_mode=execution_mode)
            yield {"type": "specialist_result", "data": item}
        # ── end specialist routing ───────────────────────────────────────────

        # For anomaly_detection intent, explicitly flag anomalies in each result set.
        if intent.get("intent") == "anomaly_detection":
            yield {"type": "step", "data": {"step": "anomaly_scan", "message": "Scanning result sets for anomalies..."}}
            detector = AnomalyDetector()
            anomaly_findings: list[dict] = []
            for result in query_results:
                if result.get("success") and result.get("rows") and result.get("columns"):
                    anomalies = detector.detect(result["rows"], result["columns"])
                    for a in anomalies:
                        a_copy = dict(a)
                        a_copy["task_id"] = result.get("task_id")
                        anomaly_findings.append(a_copy)
            if anomaly_findings:
                analysis.setdefault("anomaly_findings", []).extend(anomaly_findings)

        hypotheses = {"hypotheses": []}
        if intent.get("intent") == "diagnostic" and analysis.get("needs_deeper_investigation"):
            yield {"type": "step", "data": {"step": "hypothesis_generation", "message": "Generating hypotheses..."}}
            hypotheses = await self.hypothesis_agent.run(user_question, analysis, schema_str)
            for hyp in hypotheses.get("hypotheses", [])[:2]:
                validation_query = hyp.get("validation_query")
                if not isinstance(validation_query, str) or not validation_query.strip():
                    continue
                yield {
                    "type": "step",
                    "data": {"step": "hypothesis_validation", "message": f"Validating: {hyp['hypothesis'][:60]}..."},
                }
                val_sql_result = await self.sql_gen.run({"id": "VAL", "description": validation_query,
                    "question": validation_query, "inspected_schema": schema, "allow_local_fallback": False}, schema_str, query_results)
                if val_sql_result.get("sql") is None:
                    query_results.append({**val_sql_result, "success": False, "rows": [], "columns": [],
                        "row_count": 0, "error": val_sql_result.get("generation_error"), "is_validation": True,
                        "execution_attempted": False})
                    continue
                val_exec = await self.executor.execute(connection_string, val_sql_result["sql"])
                query_results.append({**val_sql_result, **val_exec, "is_validation": True, "execution_attempted": True})

        yield {"type": "step", "data": {"step": "insight_generation", "message": "Composing analysis..."}}
        full_insight = ""
        local_evidence = any(r.get("generation_mode") in {"deterministic", "unavailable"} for r in query_results)
        if local_evidence or not any(r.get("success") and r.get("rows") for r in query_results):
            full_insight = evidence_narrative(mask_pii_in_query_results(query_results), provider_unavailable=local_evidence)
            yield {"type": "insight_token", "data": {"token": full_insight}}
        else:
            async for token in self.insight_agent.stream(
                user_question=user_question,
                intent=intent,
                plan=plan,
                query_results=query_results,
                analysis=analysis,
                similar_queries=similar_past,
                specialist_results=specialist_results,
            ):
                full_insight += token
                yield {"type": "insight_token", "data": {"token": token}}

        await memory.add_entry(user_question, full_insight)
        await vector_memory.store(user_question, full_insight, connection_id=connection_id)

        # Persist results as composable artifacts in the ArtifactStore.
        artifact_store = default_artifact_store
        for result in query_results:
            if result.get("success") and result.get("rows"):
                artifact_store.create(
                    type="table",
                    content={"columns": result.get("columns", []), "rows": result.get("rows", [])[:5]},
                    session_id=session_id,
                    source=result.get("task_description", "query"),
                    metadata={"task_id": result.get("task_id"), "sql": result.get("sql")},
                )
            if result.get("chart_spec"):
                artifact_store.create(
                    type="chart",
                    content=result["chart_spec"],
                    session_id=session_id,
                    source=result.get("task_description", "query"),
                    metadata={"task_id": result.get("task_id")},
                )
        artifact_store.create(
            type="analysis",
            content=analysis,
            session_id=session_id,
            source="result_analysis",
        )
        artifact_store.create(
            type="insight",
            content=full_insight,
            session_id=session_id,
            source="insight_generation",
        )
        artifacts_summary = [
            {"id": a.id, "type": a.type, "source": a.source, "created_at": a.created_at}
            for a in artifact_store.list(session_id=session_id)
        ]

        total_time = int((time.monotonic() - start_time) * 1000)
        yield {
            "type": "done",
            "data": {
                "execution_time_ms": total_time,
                "queries_executed": sum(bool(result.get("execution_attempted")) for result in query_results),
                "anomalies_found": len(analysis.get("statistical_anomalies", [])),
                "final_insight": full_insight,
                "intent": intent,
                "plan": plan,
                "analysis": analysis,
                "hypotheses": hypotheses,
                "query_results": [
                    {
                        "task_id": result.get("task_id"),
                        "task_description": result.get("task_description"),
                        "sql": result.get("sql"),
                        "success": result.get("success"),
                        "row_count": result.get("row_count", 0),
                        "error": result.get("error"),
                        "generation_mode": result.get("generation_mode"),
                        "generation_scope": result.get("generation_scope"),
                        "execution_attempted": result.get("execution_attempted", False),
                    }
                    for result in query_results
                ],
                "artifacts": artifacts_summary,
                "specialist_results": specialist_results,
            },
        }

