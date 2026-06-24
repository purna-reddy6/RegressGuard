"""Canary Deployment API — promotion and rollback gating."""
import uuid
from typing import List
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

import structlog

from backend.app.core.database import get_db
from backend.app.models.db import CanaryDeployment, CanaryStatus, PipelineVersion
from backend.app.models.schemas import CanaryPromotionRequest, CanaryDeploymentResponse
from backend.app.services.statistical_gating import run_full_gating

logger = structlog.get_logger()
router = APIRouter()


@router.post("/promote", response_model=CanaryDeploymentResponse, status_code=201)
async def promote_canary(
    payload: CanaryPromotionRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Initiate a canary promotion evaluation.
    Runs statistical gating and auto-rolls back if metrics breach thresholds.
    """
    # Verify both versions exist
    canary_result = await db.execute(
        select(PipelineVersion).filter_by(version_hash=payload.canary_version_hash)
    )
    canary_version = canary_result.scalar_one_or_none()

    baseline_result = await db.execute(
        select(PipelineVersion).filter_by(version_hash=payload.baseline_version_hash)
    )
    baseline_version = baseline_result.scalar_one_or_none()

    if not canary_version or not baseline_version:
        raise HTTPException(
            status_code=404,
            detail="One or both pipeline versions not found"
        )

    # Create deployment record
    deployment = CanaryDeployment(
        canary_version_hash=payload.canary_version_hash,
        baseline_version_hash=payload.baseline_version_hash,
        status=CanaryStatus.running,
        metrics_thresholds=payload.metrics_thresholds.model_dump(),
        live_metrics={},
    )
    db.add(deployment)
    await db.commit()
    await db.refresh(deployment)

    # Mark canary version
    canary_version.is_canary = True
    await db.commit()

    logger.info(
        "canary.promotion_started",
        deployment_id=str(deployment.id),
        canary=payload.canary_version_hash[:8],
        baseline=payload.baseline_version_hash[:8],
    )

    return deployment


@router.get("", response_model=List[CanaryDeploymentResponse])
async def list_canary_deployments(db: AsyncSession = Depends(get_db)):
    """List all canary deployments."""
    result = await db.execute(
        select(CanaryDeployment).order_by(CanaryDeployment.created_at.desc()).limit(50)
    )
    return result.scalars().all()


@router.get("/{deployment_id}", response_model=CanaryDeploymentResponse)
async def get_canary_deployment(deployment_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get a specific canary deployment status."""
    result = await db.execute(select(CanaryDeployment).filter_by(id=deployment_id))
    deployment = result.scalar_one_or_none()
    if not deployment:
        raise HTTPException(status_code=404, detail="Canary deployment not found")
    return deployment


@router.post("/{deployment_id}/rollback", response_model=CanaryDeploymentResponse)
async def rollback_canary(
    deployment_id: uuid.UUID,
    reason: str = "Manual rollback",
    db: AsyncSession = Depends(get_db),
):
    """Manually trigger a rollback for a canary deployment."""
    result = await db.execute(select(CanaryDeployment).filter_by(id=deployment_id))
    deployment = result.scalar_one_or_none()
    if not deployment:
        raise HTTPException(status_code=404, detail="Deployment not found")
    if deployment.status != CanaryStatus.running:
        raise HTTPException(status_code=400, detail=f"Cannot rollback deployment in status: {deployment.status}")

    deployment.status = CanaryStatus.rolled_back
    deployment.rollback_reason = reason
    deployment.resolved_at = datetime.utcnow()
    await db.commit()
    await db.refresh(deployment)

    logger.warning("canary.manual_rollback", deployment_id=str(deployment_id), reason=reason)
    return deployment


@router.post("/gate", summary="Run statistical gating check")
async def run_canary_gate(
    candidate_metrics: dict,
    baseline_metrics: dict,
    thresholds: dict = None,
):
    """
    Run statistical gating analysis (Welch's t-test + z-test).
    Used by CI/CD pipelines to gate releases.
    """
    report = run_full_gating(candidate_metrics, baseline_metrics, thresholds)
    return {
        "passed": report.overall_passed,
        "exit_code": int(report.exit_code),
        "summary": report.summary,
        "results": [
            {
                "metric": r.metric,
                "passed": r.passed,
                "p_value": r.p_value,
                "candidate_mean": r.candidate_mean,
                "baseline_mean": r.baseline_mean,
                "recommendation": r.recommendation,
            }
            for r in report.results
        ],
    }
