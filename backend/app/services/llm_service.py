from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

import httpx
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import get_settings
from app.memory.query_cache import QueryCache
from app.tools.chart_recommender import recommend_chart
from app.tools.grounded_sql import evidence_narrative

try:  # pragma: no cover - optional dependency
    from openai import APIError, AsyncOpenAI, RateLimitError
except Exception:  # pragma: no cover - fallback
    AsyncOpenAI = None

    class RateLimitError(Exception):
        pass

    class APIError(Exception):
        pass


logger = structlog.get_logger()
settings = get_settings()

# Sentinel returned by the offline LLM fallback when it cannot produce a valid
# SQL fix. It intentionally fails ``sql_validator`` (does not start with
# SELECT/WITH), so callers surface a clear failure instead of silently emitting
# a fake "successful" placeholder query.
LOCAL_SQL_FIX_UNAVAILABLE = "SQL_FIX_UNAVAILABLE_LOCAL_MODE"
LOCAL_SQL_GENERATION_UNAVAILABLE = "SQL_GENERATION_UNAVAILABLE_LOCAL_MODE"


def _extract_json_text(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.replace("json\n", "", 1).replace("sql\n", "", 1)
    return text.strip()


def _local_question_text(user_prompt: str) -> str:
    match = re.search(r"Question:\s*(.+)", user_prompt, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    match = re.search(r"User Question:\s*(.+)", user_prompt, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return user_prompt[:400]


def _local_intent(question: str) -> dict[str, Any]:
    q = question.lower()
    if any(word in q for word in ["what if", "if we", "simulate", "scenario", "impact"]):
        intent = "simulation"
    elif any(word in q for word in ["anomal", "unusual", "outlier", "spike", "drop"]):
        intent = "anomaly_detection" if "anomal" in q or "unusual" in q or "outlier" in q else "diagnostic"
    elif any(word in q for word in ["why", "cause", "dropped", "fall", "decrease", "increase"]):
        intent = "diagnostic"
    elif any(word in q for word in ["forecast", "predict", "next month", "next week"]):
        intent = "predictive"
    elif any(word in q for word in ["compare", "versus", "vs"]):
        intent = "comparative"
    else:
        intent = "exploratory"
    return {
        "intent": intent,
        "confidence": 0.76,
        "entities": {
            "metrics": [word for word in ["revenue", "profit", "sales", "cost", "margin"] if word in q],
            "time_period": "last month" if "last month" in q else ("this month" if "this month" in q else None),
            "dimensions": [word for word in ["region", "product", "segment", "category"] if word in q],
            "conditions": [],
            "comparison_period": "previous month" if "month" in q else None,
        },
        "requires_multiple_queries": intent in {"diagnostic", "comparative", "simulation"},
        "complexity": "complex" if intent in {"diagnostic", "simulation"} else "medium",
    }


def _local_plan(question: str, intent: dict[str, Any], schema_context: str) -> dict[str, Any]:
    q = question.lower()
    if intent.get("intent") == "simulation":
        tasks = [
            {"id": "T1", "description": "Establish current baseline metrics", "purpose": "Measure current state", "depends_on": [], "expected_output": "Baseline metric rows"},
            {"id": "T2", "description": "Apply the hypothetical change and project impact", "purpose": "Estimate directional impact", "depends_on": ["T1"], "expected_output": "Projected metric rows"},
        ]
    elif intent.get("intent") == "diagnostic":
        tasks = [
            {"id": "T1", "description": "Measure the headline metric and compare it to the prior period", "purpose": "Quantify change", "depends_on": [], "expected_output": "Period-over-period totals"},
            {"id": "T2", "description": "Break the metric down by the most relevant dimension", "purpose": "Find contributor segments", "depends_on": ["T1"], "expected_output": "Dimension totals"},
            {"id": "T3", "description": "Check whether volume, price, or mix changed", "purpose": "Isolate root cause", "depends_on": ["T2"], "expected_output": "Supporting diagnostics"},
        ]
    elif intent.get("intent") == "comparative":
        tasks = [
            {"id": "T1", "description": "Compare the main metric across the requested segments", "purpose": "Establish difference", "depends_on": [], "expected_output": "Segment comparison"},
            {"id": "T2", "description": "Identify the largest positive and negative gaps", "purpose": "Highlight drivers", "depends_on": ["T1"], "expected_output": "Gap analysis"},
        ]
    else:
        tasks = [
            {"id": "T1", "description": "Summarize the core metric or distribution from the dataset", "purpose": "Provide the main answer", "depends_on": [], "expected_output": "Summary rows"},
        ]
    return {"tasks": tasks, "analysis_strategy": "Start broad, then drill into the most likely drivers."}


def _local_analysis(results_summary: list[dict[str, Any]]) -> dict[str, Any]:
    findings = [f"Query returned {result.get('row_count', 0)} rows."
                for result in results_summary if isinstance(result, dict) and result.get("sample")]
    return {
        "summary": findings[0] if findings else "No returned data was available for analysis.",
        "trends": [],
        "anomalies": [],
        "key_findings": findings[:3],
        "needs_deeper_investigation": [],
    }


def _local_hypotheses(question: str, analysis: dict[str, Any]) -> dict[str, Any]:
    hypotheses = []
    for finding in analysis.get("key_findings", [])[:3]:
        hypotheses.append(
            {
                "hypothesis": f"{finding} This may be driven by a shift in mix or a change in the underlying volume.",
                "validation_query": "",
                "expected_signal": "Requires a schema-grounded segment comparison.",
                "priority": "high",
            }
        )
    if not hypotheses:
        hypotheses.append(
            {
                "hypothesis": "No strong signal emerged, so the issue may be concentrated in a small segment.",
                "validation_query": "",
                "expected_signal": "Requires a schema-grounded segment comparison.",
                "priority": "medium",
            }
        )
    return {"hypotheses": hypotheses}


def _local_insight(question: str, intent: dict[str, Any], plan: dict[str, Any], query_results: list[dict[str, Any]], analysis: dict[str, Any]) -> str:
    return evidence_narrative(query_results, provider_unavailable=True)


class LLMService:
    def __init__(self) -> None:
        self.client = AsyncOpenAI(api_key=settings.openai_api_key, timeout=settings.llm_timeout_seconds) if AsyncOpenAI and settings.openai_api_key else None
        self.model = settings.llm_model
        self.cache = QueryCache()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 2000,
        use_cache: bool = True,
    ) -> str:
        cache_key = f"{system_prompt}::{user_prompt}::{temperature}::{max_tokens}"
        if use_cache:
            cached = await self.cache.get(cache_key)
            if cached:
                return cached

        result: str | None = None

        if self.client is not None:
            try:
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                result = response.choices[0].message.content or ""
            except RateLimitError:
                logger.warning("openai_rate_limit_fallback_to_ollama")
            except APIError as exc:
                logger.error("openai_api_error", error=str(exc))
            except Exception as exc:
                logger.error("openai_unknown_error", error=str(exc))

        if not result or not result.strip():
            result = await self._ollama_complete(system_prompt, user_prompt, temperature, max_tokens)

        if not result or not result.strip():
            result = self._local_complete(system_prompt, user_prompt)

        if use_cache and result:
            await self.cache.set(cache_key, result)
        return result

    async def _ollama_complete(
        self, system_prompt: str, user_prompt: str, temperature: float, max_tokens: int
    ) -> str | None:
        """Call a self-hosted Ollama endpoint as a privacy-preserving LLM tier.

        Returns ``None`` when Ollama is not configured or the request fails, so
        the caller can continue to the deterministic offline fallback.
        """
        if not settings.ollama_base_url:
            return None
        try:
            async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
                response = await client.post(
                    f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                    json={
                        "model": settings.ollama_model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "stream": False,
                        "options": {"temperature": temperature, "num_predict": max_tokens},
                    },
                )
                response.raise_for_status()
                payload = response.json()
                return payload.get("message", {}).get("content")
        except Exception as exc:
            logger.warning("ollama_completion_error", error=str(exc))
            return None

    async def stream_complete(self, system_prompt: str, user_prompt: str):
        text = await self.complete(system_prompt, user_prompt, temperature=0.2, max_tokens=3000, use_cache=False)
        words = text.split()
        for word in words:
            yield word + " "

    def _local_complete(self, system_prompt: str, user_prompt: str) -> str:
        prompt = system_prompt.lower()
        question = _local_question_text(user_prompt)
        if "intent classification expert" in prompt:
            return json.dumps(_local_intent(question))
        if "decomposing analytical questions" in prompt:
            intent = _local_intent(question)
            schema_match = re.search(r"Schema:\n(.+)", user_prompt, re.DOTALL)
            schema_context = schema_match.group(1) if schema_match else ""
            return json.dumps(_local_plan(question, intent, schema_context))
        if "expert postgresql query writer" in prompt:
            return LOCAL_SQL_GENERATION_UNAVAILABLE
        if "expert postgresql debugger" in prompt:
            return LOCAL_SQL_FIX_UNAVAILABLE
        if "quantitative data analyst" in prompt:
            try:
                summary_match = re.search(r"Query results to analyze:\n(.*)", user_prompt, re.DOTALL)
                results = json.loads(summary_match.group(1)) if summary_match else []
            except Exception:
                results = []
            return json.dumps(_local_analysis(results))
        if "business analyst explaining simulation results" in prompt or "synthesiz" in prompt:
            match = re.search(r"^Query results: (.*)$", user_prompt, re.MULTILINE)
            try:
                query_results = json.loads(match.group(1)) if match else []
                if not isinstance(query_results, list):
                    query_results = []
            except (ValueError, TypeError):
                query_results = []
            return evidence_narrative(query_results, provider_unavailable=True)
        if "hypothesis" in prompt:
            try:
                analysis_match = re.search(r"Analysis:\s*(\{.*\})", user_prompt, re.DOTALL)
                analysis = json.loads(analysis_match.group(1)) if analysis_match else {}
            except Exception:
                analysis = {}
            return json.dumps(_local_hypotheses(question, analysis))
        if "data visualization expert" in prompt:
            # Non-greedy match so the columns array does not swallow the
            # "Sample rows" line that follows it (greedy `\[.*\]` with
            # re.DOTALL spans both and breaks json parsing).
            cols_match = re.search(r"Columns:\s*(\[.*?\])\s*\n", user_prompt, re.DOTALL)
            rows_match = re.search(r"Sample rows:\s*(\[.*\])", user_prompt, re.DOTALL)
            task_match = re.search(r"Task:\s*(.+)", user_prompt)
            try:
                columns = json.loads(cols_match.group(1)) if cols_match else []
            except Exception:
                columns = []
            try:
                rows = json.loads(rows_match.group(1)) if rows_match else []
            except Exception:
                rows = []
            task_description = task_match.group(1).strip() if task_match else None
            return json.dumps(recommend_chart(columns, rows, task_description))
        return question
