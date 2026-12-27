"""Private, bounded HTTP runner for a configured set of specialist skills."""

from __future__ import annotations

import inspect
import os
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import get_settings
from app.middleware.request_logger import RequestLoggerMiddleware
from app.middleware.request_size import RequestSizeLimitMiddleware
from app.workers.common import enforce_specialist_limits, require_worker_token
from app.workers.contract import WORKER_CONTRACT_VERSION

app = FastAPI(title="MetricTrace Specialist Worker", version="2.0.0", docs_url=None)
app.add_middleware(
    RequestSizeLimitMiddleware,
    limit_resolver=lambda: get_settings().worker_max_request_bytes,
)
app.add_middleware(RequestLoggerMiddleware)


class Invocation(BaseModel):
    skill: str = Field(min_length=1, max_length=100)
    params: dict[str, Any] = Field(default_factory=dict)


def _allowed_specialists() -> set[str]:
    return {part.strip() for part in os.getenv("WORKER_SPECIALISTS", "").split(",") if part.strip()}


def _skills(instance: Any) -> dict[str, Any]:
    return {
        getattr(method, "__skill_name__"): method
        for _, method in inspect.getmembers(instance, predicate=callable)
        if getattr(method, "__skill_name__", None)
    }


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "worker_contract": WORKER_CONTRACT_VERSION, "worker_kind": "specialist",
            "specialists": sorted(_allowed_specialists())}


@app.post("/v1/specialists/{specialist_id}/invoke", dependencies=[Depends(require_worker_token)])
async def invoke(specialist_id: str, body: Invocation) -> dict[str, Any]:
    if specialist_id not in _allowed_specialists():
        raise HTTPException(status_code=404, detail="This specialist is not assigned to this worker.")
    enforce_specialist_limits(body.params)

    from app.specialists import get_specialist_class

    specialist_class = get_specialist_class(specialist_id)
    if specialist_class is None:
        raise HTTPException(status_code=501, detail="This specialist requires pipeline orchestration.")
    method = _skills(specialist_class()).get(body.skill)
    if method is None:
        raise HTTPException(status_code=404, detail="Unknown specialist skill.")
    try:
        inspect.signature(method).bind(**body.params)
        result = await method(**body.params)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid skill parameters: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Specialist execution failed.") from exc
    return {"worker_contract": WORKER_CONTRACT_VERSION, "specialist_id": specialist_id, "skill": body.skill, "result": result}
