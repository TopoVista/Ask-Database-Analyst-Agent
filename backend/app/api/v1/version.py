"""Build identity and API contract version endpoint.

GET /api/v1/version  — no authentication required.

Returns only safe, sanitized build metadata.  Never exposes secrets,
filesystem paths, database credentials or internal environment variables.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/version", tags=["version"])

# API contract version: increment the minor when new stable events are added,
# the major when backwards-incompatible changes are made to the SSE contract.
API_CONTRACT_VERSION = "2.1.0"

# Application version — matches main.py FastAPI version string.
APP_VERSION = "2.0.0"


class VersionResponse(BaseModel):
    app_version: str
    api_contract_version: str
    commit_sha: str | None
    build_timestamp: str | None
    environment: str
    python_version: str
    features: list[str]


def _safe_commit() -> str | None:
    """Read commit SHA from env var injected at build time.  Never read .git."""
    sha = os.environ.get("GIT_COMMIT_SHA") or os.environ.get("RENDER_GIT_COMMIT")
    if sha and len(sha) >= 7:
        return sha[:12]  # short SHA only
    return None


def _build_timestamp() -> str | None:
    ts = os.environ.get("BUILD_TIMESTAMP") or os.environ.get("RENDER_BUILD_ID")
    if ts:
        return ts[:32]  # truncate, never expose full paths
    return None


@router.get("", response_model=VersionResponse)
async def get_version():
    """Return sanitized build identity information."""
    from app.config import get_settings
    settings = get_settings()

    return VersionResponse(
        app_version=APP_VERSION,
        api_contract_version=API_CONTRACT_VERSION,
        commit_sha=_safe_commit(),
        build_timestamp=_build_timestamp(),
        environment=settings.environment,
        python_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        features=[
            "document_analysis",
            "multi_attachment_investigation",
            "historical_replay",
            "dataset_diff",
            "sql_regression",
            "metric_contracts",
            "investigation_persistence",
            "streaming_sse",
        ],
    )
