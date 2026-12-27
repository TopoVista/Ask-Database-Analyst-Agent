from __future__ import annotations

from app.agents.base import BaseAgent
from app.config import get_settings
from app.services.llm_service import LOCAL_SQL_GENERATION_UNAVAILABLE
from app.tools.grounded_sql import build_grounded_query, data_query_reason
from app.services.redaction import mask_pii_in_rows
from app.tools.sql_validator import validate_sql


SQL_GEN_SYSTEM_PROMPT = """You are an expert PostgreSQL query writer.

Rules:
- Write only valid PostgreSQL syntax
- Always use table aliases
- Use CTEs for complex queries
- Never use SELECT * — specify columns explicitly
- Always include appropriate WHERE clauses for time filtering
- Use date_trunc for time grouping
- Return ONLY the SQL query, no explanation, no markdown backticks

For time periods, use:
- "last month": WHERE date_col >= date_trunc('month', NOW() - INTERVAL '1 month') AND date_col < date_trunc('month', NOW())
- "this month": WHERE date_col >= date_trunc('month', NOW())
- "last week": WHERE date_col >= NOW() - INTERVAL '7 days'"""

SQL_FIX_SYSTEM_PROMPT = """You are an expert PostgreSQL debugger.
Given a failing SQL query and its error, return ONLY the corrected SQL query.
No explanation. No markdown. Just the fixed SQL."""


def _strip_sql_fences(sql: str) -> str:
    cleaned = sql.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned[3:]
        if cleaned.lower().startswith("sql"):
            cleaned = cleaned[3:]
        cleaned = cleaned.strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
    return cleaned.strip()


class SQLGeneratorAgent(BaseAgent):
    async def run(
        self,
        task: dict,
        schema_context: str,
        previous_results: list[dict],
        max_retries: int = 3,
    ) -> dict:
        context_str = ""
        if previous_results:
            context_str = "\nPrevious query results context:\n"
            for result in previous_results[-2:]:
                safe_rows = mask_pii_in_rows(result.get("rows", []))
                context_str += f"- {result.get('task_description', 'Task')}: {str(safe_rows)[:200]}\n"

        question = task.get("question", task["description"])
        schema = task.get("inspected_schema")
        prompt = f"""Question: {question}
Task: {task['description']}
Purpose: {task.get('purpose', '')}
Schema:
{schema_context}
{context_str}"""

        sql = await self.llm.complete(
            system_prompt=SQL_GEN_SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.0,
            max_tokens=1000,
            use_cache=False,
        )
        base = {"task_id": task["id"], "task_description": task["description"]}
        sql = _strip_sql_fences(sql or "")
        mode = "provider"
        scope = ""
        if sql == LOCAL_SQL_GENERATION_UNAVAILABLE:
            mode = "deterministic"
            if task.get("allow_local_fallback", True) is False:
                return {**base, "sql": None, "generation_mode": "unavailable",
                        "generation_error": "The SQL model is unavailable; this validation task was not executed."}
            grounded = build_grounded_query(question, schema, get_settings().max_query_rows)
            if grounded.sql is None:
                return {**base, "sql": None, "generation_mode": "unavailable",
                        "generation_error": "The SQL model provider is unavailable. " + grounded.reason}
            sql = grounded.sql
            scope = grounded.scope
        validation = validate_sql(sql)
        reason = validation.reason if not validation.is_valid else data_query_reason(sql, schema)
        if reason:
            self.logger.warning("sql_generation_rejected", reason=reason)
            return {**base, "sql": None, "generation_mode": "unavailable" if mode == "deterministic" else "rejected",
                    "generation_error": reason}
        return {**base, "sql": validation.normalized_sql, "generation_mode": mode, "generation_scope": scope}

    async def fix_sql(self, sql: str, error: str, schema_context: str, inspected_schema: dict | None = None) -> str | None:
        """Attempt to repair a failing query.

        Returns the fixed SQL string, or ``None`` if a repair could not be
        produced/validated — signalling the caller to surface an explicit
        failure rather than silently substituting a fake placeholder query.
        """
        prompt = f"""Failing SQL:
{sql}

Error: {error}

Schema context:
{schema_context}"""
        fixed = await self.llm.complete(
            system_prompt=SQL_FIX_SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.0,
            max_tokens=800,
            use_cache=False,
        )
        fixed = _strip_sql_fences(fixed)
        validation = validate_sql(fixed)
        reason = validation.reason if not validation.is_valid else data_query_reason(fixed, inspected_schema)
        if reason:
            self.logger.warning("sql_fix_failed", reason=reason)
            return None
        return validation.normalized_sql
