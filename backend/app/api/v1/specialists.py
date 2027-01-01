"""API endpoints for specialist listing and invocation."""

from __future__ import annotations

import inspect
import math
from typing import Any, get_args, get_origin, get_type_hints

from fastapi import APIRouter, Depends, HTTPException
import structlog
from pydantic import BaseModel, Field

from app.dependencies import get_current_user, get_db
from app.config import get_settings
from app.schemas.auth import AuthenticatedUser
from app.services.user_service import ensure_user

router = APIRouter(prefix="/specialists", tags=["specialists"])
logger = structlog.get_logger()

# Only demonstrably cheap, deterministic calls get a short remote-attempt
# budget. Others retain the configured worker budget and established fallback.
_DIRECT_WORKER_TIMEOUT_SECONDS = 3.0
_DIRECT_FORECAST_MAX_HORIZON = 250
_FAST_NUMERIC_ROWS = 250
_FAST_SENTIMENT_CHARS = 16_384


def _finite_number(value: Any) -> bool:
    # Avoid bool, arbitrary strings and overflow-prone enormous integers.
    return type(value) in (int, float) and abs(value) <= 1e15 and math.isfinite(value)


def _fast_direct_worker_options(specialist_id: str, skill_name: str, params: dict[str, Any]) -> dict[str, Any]:
    """Return an isolated short budget only for bounded CPU-cheap calls."""
    eligible = False
    identity = (specialist_id, skill_name)
    if identity == ("time_series_forecaster", "forecast"):
        values = params.get("values")
        horizon = params.get("horizon", 5)
        eligible = (
            isinstance(values, list) and len(values) <= _FAST_NUMERIC_ROWS
            and all(_finite_number(value) for value in values)
            and type(horizon) is int and 1 <= horizon <= 100
        )
    elif identity == ("nlp_text_analyst", "sentiment"):
        text = params.get("text")
        eligible = isinstance(text, str) and len(text) <= _FAST_SENTIMENT_CHARS
    elif identity == ("anomaly_advanced", "iqr_detect"):
        rows, column = params.get("data"), params.get("column")
        eligible = (
            isinstance(column, str) and len(column) <= 128
            and isinstance(rows, list) and len(rows) <= _FAST_NUMERIC_ROWS
            and all(
                isinstance(row, dict) and len(row) <= 5 and column in row
                and _finite_number(row[column])
                and all(
                    isinstance(key, str) and len(key) <= 128
                    and (value is None or isinstance(value, bool) or _finite_number(value)
                         or (isinstance(value, str) and len(value) <= 256))
                    for key, value in row.items()
                )
                for row in rows
            )
        )
    return (
        {"timeout_seconds": _DIRECT_WORKER_TIMEOUT_SECONDS, "cooldown_scope": "direct-short"}
        if eligible else {}
    )


class InvokeRequest(BaseModel):
    skill: str = Field(min_length=1, max_length=100)
    params: dict[str, Any] = Field(default_factory=dict)


def _registered_skills(instance: Any) -> dict[str, Any]:
    return {
        getattr(method, "__skill_name__"): method
        for _, method in inspect.getmembers(instance, predicate=callable)
        if getattr(method, "__skill_name__", None)
    }


def _input_kind(annotation: Any) -> str:
    origin = get_origin(annotation)
    if origin is list:
        item = get_args(annotation)[0] if get_args(annotation) else Any
        return "rows" if get_origin(item) is dict or item is dict else "list"
    if annotation in (int, float):
        return "number"
    if annotation is bool:
        return "boolean"
    if get_origin(annotation) is dict or annotation is dict:
        return "object"
    return "text"


def _skill_inputs(method: Any) -> list[dict[str, Any]]:
    hints = get_type_hints(method)
    return [
        {
            "name": parameter.name,
            "kind": _input_kind(hints.get(parameter.name, parameter.annotation)),
            "required": parameter.default is inspect.Parameter.empty,
            "default": None if parameter.default is inspect.Parameter.empty else parameter.default,
        }
        for parameter in inspect.signature(method).parameters.values()
        if parameter.name != "self"
    ]


def _specialist_payload(spec: Any, cls: type | None) -> dict[str, Any]:
    """Expose callable skill names, not the broader capability labels."""
    methods = _registered_skills(cls()) if cls is not None else {}
    skills = sorted(methods)
    if cls is None:
        execution_preference = "pipeline"
    else:
        from app.services.worker_client import specialist_worker_url

        execution_preference = "isolated_worker" if specialist_worker_url(spec.id) else "local"
    return {
        "id": spec.id,
        "name": spec.name,
        "description": spec.description,
        "capabilities": spec.capabilities,
        "supported_data_types": spec.supported_data_types,
        "tools": spec.tools,
        "available": spec.available,
        "direct_invocation": cls is not None,
        "execution_preference": execution_preference,
        "skills": skills,
        "skill_inputs": {name: _skill_inputs(methods[name]) for name in skills},
    }


def _enforce_direct_input_limits(params: dict[str, Any]) -> None:
    """Keep in-process pure-Python specialists bounded on small instances."""
    settings = get_settings()
    for key in ("data", "rows", "values"):
        value = params.get(key)
        if isinstance(value, list) and len(value) > settings.max_specialist_rows:
            raise HTTPException(
                status_code=422,
                detail=f"'{key}' is limited to {settings.max_specialist_rows} items for direct specialist runs.",
            )
    columns = params.get("columns")
    if isinstance(columns, list) and len(columns) > settings.max_specialist_columns:
        raise HTTPException(
            status_code=422,
            detail=f"'columns' is limited to {settings.max_specialist_columns} items for direct specialist runs.",
        )


@router.get("")
@router.get("/")
async def list_specialists(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """List all registered specialists with their capabilities."""
    await ensure_user(db, current_user)

    from app.specialists import get_specialist_class, specialist_registry

    specialists = specialist_registry.list(available_only=False)
    return {
        "specialists": [
            _specialist_payload(s, get_specialist_class(s.id))
            for s in specialists
        ],
        "count": len(specialists),
    }


@router.get("/{specialist_id}")
async def get_specialist(
    specialist_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Get details of a specific specialist."""
    await ensure_user(db, current_user)

    from app.specialists import get_specialist_class, specialist_registry

    spec = specialist_registry.metadata(specialist_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Specialist '{specialist_id}' not found")

    return _specialist_payload(spec, get_specialist_class(spec.id))


@router.post("/{specialist_id}/invoke")
async def invoke_specialist(
    specialist_id: str,
    body: InvokeRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Invoke a specific skill on a specialist directly.

    Example request body::

        {
            "skill": "sentiment",
            "params": {"text": "This product is amazing!"}
        }

    Returns the raw skill output as JSON. All specialist skills are pure Python
    and execute in-process — no external API calls required.
    """
    await ensure_user(db, current_user)

    from app.specialists import specialist_registry, get_specialist_class

    spec = specialist_registry.metadata(specialist_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Specialist '{specialist_id}' not found")

    if not spec.available:
        raise HTTPException(
            status_code=503,
            detail=f"Specialist '{specialist_id}' is not currently available.",
        )

    cls = get_specialist_class(specialist_id)
    if cls is None:
        raise HTTPException(
            status_code=501,
            detail=f"Specialist '{specialist_id}' has no invokable implementation (pipeline-only).",
        )

    _enforce_direct_input_limits(body.params)

    # Only explicitly decorated skills are public. Never allow a client to
    # call an arbitrary public method (for example register or helper methods).
    instance = cls()
    registered_skills = _registered_skills(instance)
    skill_method = registered_skills.get(body.skill)
    if skill_method is None:
        raise HTTPException(
            status_code=404,
            detail=f"Skill '{body.skill}' not found on specialist '{specialist_id}'. "
            f"Available: {sorted(registered_skills)}",
        )

    try:
        inspect.signature(skill_method).bind(**body.params)
    except TypeError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid parameters for skill '{body.skill}': {exc}",
        ) from exc

    # The forecast result contains one entry per horizon step; reject
    # unbounded allocations before either remote or local calculation.
    if (specialist_id, body.skill) == ("time_series_forecaster", "forecast"):
        horizon = body.params.get("horizon", 5)
        if type(horizon) is not int or not 1 <= horizon <= _DIRECT_FORECAST_MAX_HORIZON:
            raise HTTPException(
                status_code=422,
                detail=f"Forecast horizon must be an integer from 1 to {_DIRECT_FORECAST_MAX_HORIZON}.",
            )

    # A configured mapping assigns this specialist to an isolated Render
    # worker. Browser clients still call only this authenticated API, never a
    # worker URL directly. A free-tier worker can be cold or briefly
    # unavailable, so direct invocations use the same bounded local fallback
    # as the chat pipeline instead of failing an otherwise safe request.
    from app.services.worker_client import (
        SpecialistWorkerClient,
        WorkerUnavailableError,
        specialist_worker_url,
    )

    # This evidence-bearing review stays in-process; no worker receives its
    # observation references or scope. The older generic skills are unchanged.
    local_evidence_review = (specialist_id, body.skill) == ("time_series_forecaster", "monthly_actual_forecast")
    remote_url = None if local_evidence_review else specialist_worker_url(specialist_id)
    if remote_url:
        try:
            result = await SpecialistWorkerClient(remote_url).invoke(
                specialist_id, body.skill, body.params,
                **_fast_direct_worker_options(specialist_id, body.skill, body.params),
            )
        except WorkerUnavailableError:
            logger.warning("specialist_worker_fallback", specialist_id=specialist_id, skill=body.skill)
            execution_mode = "local_fallback"
        else:
            return {
                "specialist_id": specialist_id,
                "skill": body.skill,
                "result": result,
                "execution_mode": "isolated_worker",
            }
    else:
        execution_mode = "local"

    try:
        result = await skill_method(**body.params)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid parameters for skill '{body.skill}': {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("specialist_skill_failed", specialist_id=specialist_id, skill=body.skill)
        raise HTTPException(
            status_code=500,
            detail="Specialist execution failed. Please retry with valid input.",
        ) from exc

    return {
        "specialist_id": specialist_id,
        "skill": body.skill,
        "result": result,
        "execution_mode": execution_mode,
    }
