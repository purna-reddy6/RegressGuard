"""Automated Prompt Repair API."""
import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

import structlog

from backend.app.core.database import get_db
from backend.app.models.db import PromptRepairJob, RepairStatus, EvaluationRun, PipelineVersion
from backend.app.models.schemas import RepairTriggerRequest, RepairJobResponse

logger = structlog.get_logger()
router = APIRouter()


@router.post("/trigger", response_model=RepairJobResponse, status_code=201)
async def trigger_repair(
    payload: RepairTriggerRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Trigger automated prompt repair via PRISM + OPRO.
    Creates a repair job and dispatches it to Celery workers.
    """
    # Validate pipeline version
    version_result = await db.execute(
        select(PipelineVersion).filter_by(id=payload.pipeline_version_id)
    )
    if not version_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Pipeline version not found")

    # Validate evaluation run
    run_result = await db.execute(
        select(EvaluationRun).filter_by(id=payload.failing_run_id)
    )
    if not run_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Evaluation run not found")

    # Create repair job
    job = PromptRepairJob(
        pipeline_version_id=payload.pipeline_version_id,
        failing_run_id=payload.failing_run_id,
        status=RepairStatus.analyzing,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    # Dispatch to Celery
    try:
        from backend.app.workers.evaluation_tasks import run_prompt_repair
        run_prompt_repair.delay(
            job_id=str(job.id),
            max_iterations=payload.max_iterations,
        )
        logger.info("repair.dispatched", job_id=str(job.id))
    except Exception as e:
        logger.warning("repair.celery_unavailable", error=str(e))

    return job


@router.get("", response_model=List[RepairJobResponse])
async def list_repair_jobs(
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
):
    """List prompt repair jobs."""
    result = await db.execute(
        select(PromptRepairJob).order_by(PromptRepairJob.created_at.desc()).limit(limit)
    )
    return result.scalars().all()


@router.get("/{job_id}", response_model=RepairJobResponse)
async def get_repair_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get prompt repair job status and results."""
    result = await db.execute(select(PromptRepairJob).filter_by(id=job_id))
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Repair job not found")
    return job
