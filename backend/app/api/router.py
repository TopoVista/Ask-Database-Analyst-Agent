from fastapi import APIRouter

from app.api.v1 import (
    auth,
    cohort_retention,
    connections,
    datasets,
    documents,
    evaluation,
    investigations,
    metrictrace,
    plugins,
    queries,
    schema,
    sessions,
    settlement_review,
    simulate,
    specialists,
    version,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/v1")
api_router.include_router(cohort_retention.router, prefix="/v1")
api_router.include_router(connections.router, prefix="/v1")
api_router.include_router(datasets.router, prefix="/v1")
api_router.include_router(documents.router, prefix="/v1")
api_router.include_router(evaluation.router, prefix="/v1")
api_router.include_router(investigations.router, prefix="/v1")
api_router.include_router(metrictrace.router, prefix="/v1")
api_router.include_router(plugins.router, prefix="/v1")
api_router.include_router(queries.router, prefix="/v1")
api_router.include_router(sessions.router, prefix="/v1")
api_router.include_router(settlement_review.router, prefix="/v1")
api_router.include_router(schema.router, prefix="/v1")
api_router.include_router(simulate.router, prefix="/v1")
api_router.include_router(specialists.router, prefix="/v1")
api_router.include_router(version.router, prefix="/v1")
