"""Authenticated, stateless deterministic cohort review of an explicit CSV."""
from __future__ import annotations

from functools import partial
import anyio
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from app.dependencies import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.services.cohort_retention import MAX_COHORT_BYTES, CohortInputError, analyze_cohort_retention

router=APIRouter(prefix="/analytics",tags=["analytics"])
_WORKERS=anyio.CapacityLimiter(2)


@router.post("/cohort-retention",summary="Measure monthly retention for supplied acquisition cohorts")
async def cohort_retention(
    file:UploadFile=File(...),
    customer_column:str=Form(...,max_length=128),
    acquisition_column:str=Form(...,max_length=128),
    activity_column:str=Form(...,max_length=128),
    cohort_start:str=Form(...,max_length=7),
    cohort_end:str=Form(...,max_length=7),
    observed_through:str=Form(...,max_length=7),
    confirm_complete_population:bool=Form(default=False),
    confirm_complete_activity:bool=Form(default=False),
    current_user:AuthenticatedUser=Depends(get_current_user),
):
    """No database connection, source discovery, model, persistence or external side effect."""
    if not (confirm_complete_population and confirm_complete_activity):
        raise HTTPException(status_code=422,detail="Confirm complete population and complete closed-month activity capture before analyzing.")
    filename=file.filename or "cohorts.csv"
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=422,detail="Upload a CSV file.")
    content=await file.read(MAX_COHORT_BYTES+1)
    if len(content)>MAX_COHORT_BYTES:
        raise HTTPException(status_code=413,detail="Cohort CSV exceeds 1 MiB.")
    try:
        return await anyio.to_thread.run_sync(partial(analyze_cohort_retention,content,filename=filename,
            customer_column=customer_column,acquisition_column=acquisition_column,activity_column=activity_column,
            cohort_start=cohort_start,cohort_end=cohort_end,observed_through=observed_through,
            confirm_complete_population=confirm_complete_population,confirm_complete_activity=confirm_complete_activity),
            abandon_on_cancel=False,limiter=_WORKERS)
    except CohortInputError as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc
