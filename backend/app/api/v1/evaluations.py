"""Evaluations API — trigger and query evaluation runs."""
import uuid
from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

import structlog

from backend.app.core.database import get_db
from backend.app.models.db import EvaluationRun, EvaluationResult, Dataset, PipelineVersion, EvalStatus
from backend.app.models.schemas import (
    EvaluationRunCreate, EvaluationRunResponse, EvaluationResultResponse
)

logger = structlog.get_logger()
router = APIRouter()


@router.post("", response_model=EvaluationRunResponse, status_code=201)
async def trigger_evaluation(
    payload: EvaluationRunCreate,
    db: AsyncSession = Depends(get_db),
):
    """Trigger a new evaluation run against a dataset."""
    # Validate pipeline version exists
    version_result = await db.execute(
        select(PipelineVersion).filter_by(id=payload.pipeline_version_id)
    )
    if not version_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Pipeline version not found")

    # Validate dataset exists
    dataset_result = await db.execute(
        select(Dataset).filter_by(id=payload.dataset_id)
    )
    if not dataset_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Dataset not found")

    # Create evaluation run
    run = EvaluationRun(
        pipeline_version_id=payload.pipeline_version_id,
        dataset_id=payload.dataset_id,
        status=EvalStatus.pending,
        triggered_by=payload.triggered_by,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    # Dispatch to Celery
    try:
        from backend.app.workers.evaluation_tasks import run_evaluation
        run_evaluation.delay(
            run_id=str(run.id),
            judge_provider=payload.judge_provider,
            judge_model=payload.judge_model,
        )
        logger.info("evaluation.dispatched", run_id=str(run.id))
    except Exception as e:
        logger.warning("evaluation.celery_unavailable", error=str(e))
        # Mark as failed if Celery not available
        run.status = EvalStatus.failed
        await db.commit()

    return run


@router.get("", response_model=List[EvaluationRunResponse])
async def list_evaluations(
    pipeline_version_id: Optional[uuid.UUID] = None,
    limit: int = Query(default=20, le=100),
    db: AsyncSession = Depends(get_db),
):
    """List evaluation runs, optionally filtered by pipeline version."""
    query = select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(limit)
    if pipeline_version_id:
        query = query.filter_by(pipeline_version_id=pipeline_version_id)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/{run_id}", response_model=EvaluationRunResponse)
async def get_evaluation(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get an evaluation run by ID."""
    result = await db.execute(select(EvaluationRun).filter_by(id=run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    return run


@router.get("/{run_id}/results", response_model=List[EvaluationResultResponse])
async def get_evaluation_results(
    run_id: uuid.UUID,
    failed_only: bool = False,
    limit: int = Query(default=100, le=500),
    db: AsyncSession = Depends(get_db),
):
    """Get detailed results for an evaluation run."""
    query = select(EvaluationResult).filter_by(run_id=run_id).limit(limit)
    if failed_only:
        query = query.filter_by(passed=False)
    result = await db.execute(query.order_by(EvaluationResult.created_at.desc()))
    return result.scalars().all()


@router.delete("/{run_id}/cancel", status_code=200)
async def cancel_evaluation(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Cancel a pending or running evaluation."""
    result = await db.execute(select(EvaluationRun).filter_by(id=run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    if run.status not in [EvalStatus.pending, EvalStatus.running]:
        raise HTTPException(status_code=400, detail=f"Cannot cancel run with status: {run.status}")
    run.status = EvalStatus.cancelled
    await db.commit()
    return {"status": "cancelled", "run_id": str(run_id)}
