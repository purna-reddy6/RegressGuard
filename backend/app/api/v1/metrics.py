"""Metrics API — real-time dashboard metrics and alert management."""
import uuid
from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text

import structlog

from backend.app.core.database import get_db
from backend.app.models.db import Alert, EvaluationRun, EvalStatus
from backend.app.models.schemas import DashboardMetrics, AlertResponse

logger = structlog.get_logger()
router = APIRouter()


@router.get("/dashboard", response_model=DashboardMetrics)
async def get_dashboard_metrics(
    pipeline_version_id: Optional[uuid.UUID] = None,
    time_window_hours: int = Query(default=24, ge=1, le=168),
    db: AsyncSession = Depends(get_db),
):
    """
    Get real-time dashboard metrics for a pipeline version or all pipelines.
    Aggregates from TimescaleDB hypertable.
    """
    since = datetime.utcnow() - timedelta(hours=time_window_hours)

    # Get metrics from traces hypertable
    where_clause = "WHERE timestamp >= :since"
    params = {"since": since}

    if pipeline_version_id:
        where_clause += " AND pipeline_version_id = :pvid"
        params["pvid"] = str(pipeline_version_id)

    metrics_sql = text(f"""
        SELECT
            COUNT(*) as trace_count,
            PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY latency_ms) as latency_p50,
            PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) as latency_p95,
            SUM(token_cost) as cost_total,
            AVG(CASE WHEN has_safety_violation THEN 0.0 ELSE 1.0 END) as safety_pass_rate,
            AVG(CASE WHEN has_schema_violation THEN 1.0 ELSE 0.0 END) as schema_violation_rate,
            AVG(CASE WHEN has_tool_error THEN 1.0 ELSE 0.0 END) as tool_error_rate
        FROM traces
        {where_clause}
    """)

    try:
        result = await db.execute(metrics_sql, params)
        row = result.fetchone()
        trace_count = row.trace_count or 0
        latency_p50 = row.latency_p50
        latency_p95 = row.latency_p95
        cost_total = row.cost_total
        safety_pass_rate = row.safety_pass_rate
        schema_violation_rate = row.schema_violation_rate
        tool_error_rate = row.tool_error_rate
    except Exception as e:
        logger.warning("metrics.traces_query_failed", error=str(e))
        trace_count = 0
        latency_p50 = latency_p95 = cost_total = None
        safety_pass_rate = schema_violation_rate = tool_error_rate = None

    # Recent evaluations
    recent_runs_query = (
        select(EvaluationRun)
        .order_by(EvaluationRun.created_at.desc())
        .limit(5)
    )
    if pipeline_version_id:
        recent_runs_query = recent_runs_query.filter_by(pipeline_version_id=pipeline_version_id)

    recent_result = await db.execute(recent_runs_query)
    recent_runs = recent_result.scalars().all()
    recent_evals = [
        {
            "id": str(r.id),
            "status": r.status.value,
            "accuracy_score": r.accuracy_score,
            "total_cases": r.total_cases,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in recent_runs
    ]

    # Active alerts count
    alerts_query = select(func.count(Alert.id)).filter_by(is_resolved=False)
    if pipeline_version_id:
        alerts_query = alerts_query.filter_by(pipeline_version_id=pipeline_version_id)
    alert_result = await db.execute(alerts_query)
    active_alerts = alert_result.scalar() or 0

    # Accuracy percentiles from completed evaluation runs in the window
    accuracy_p50 = None
    accuracy_p95 = None
    try:
        acc_where = "WHERE status = 'completed' AND accuracy_score IS NOT NULL AND created_at >= :since"
        acc_params: dict = {"since": since}
        if pipeline_version_id:
            acc_where += " AND pipeline_version_id = :pvid"
            acc_params["pvid"] = str(pipeline_version_id)

        acc_sql = text(f"""
            SELECT
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY accuracy_score) AS p50,
                PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY accuracy_score) AS p95
            FROM evaluation_runs
            {acc_where}
        """)
        acc_result = await db.execute(acc_sql, acc_params)
        acc_row = acc_result.fetchone()
        if acc_row:
            accuracy_p50 = acc_row.p50
            accuracy_p95 = acc_row.p95
    except Exception as e:
        logger.warning("metrics.accuracy_query_failed", error=str(e))

    # PSI and Wasserstein from latest metrics_snapshots row
    psi_score = None
    wasserstein_distance = None
    try:
        snap_where = "WHERE snapshot_time >= :since"
        snap_params: dict = {"since": since}
        if pipeline_version_id:
            snap_where += " AND pipeline_version_id = :pvid"
            snap_params["pvid"] = str(pipeline_version_id)

        snap_sql = text(f"""
            SELECT psi_score, wasserstein_distance
            FROM metrics_snapshots
            {snap_where}
            ORDER BY snapshot_time DESC
            LIMIT 1
        """)
        snap_result = await db.execute(snap_sql, snap_params)
        snap_row = snap_result.fetchone()
        if snap_row:
            psi_score = snap_row.psi_score
            wasserstein_distance = snap_row.wasserstein_distance
    except Exception as e:
        logger.warning("metrics.snapshot_query_failed", error=str(e))

    return DashboardMetrics(
        pipeline_version_id=pipeline_version_id,
        time_window_hours=time_window_hours,
        accuracy_p50=accuracy_p50,
        accuracy_p95=accuracy_p95,
        latency_p50_ms=latency_p50,
        latency_p95_ms=latency_p95,
        token_cost_total=cost_total,
        safety_pass_rate=safety_pass_rate,
        schema_violation_rate=schema_violation_rate,
        tool_error_rate=tool_error_rate,
        psi_score=psi_score,
        wasserstein_distance=wasserstein_distance,
        trace_count=trace_count,
        active_alerts=active_alerts,
        recent_evaluations=recent_evals,
    )


@router.get("/alerts", response_model=List[AlertResponse])
async def list_alerts(
    pipeline_version_id: Optional[uuid.UUID] = None,
    resolved: bool = False,
    limit: int = Query(default=50, le=200),
    db: AsyncSession = Depends(get_db),
):
    """List alerts, optionally filtered by pipeline version and resolution status."""
    query = select(Alert).filter_by(is_resolved=resolved).order_by(Alert.created_at.desc()).limit(limit)
    if pipeline_version_id:
        query = query.filter_by(pipeline_version_id=pipeline_version_id)
    result = await db.execute(query)
    return result.scalars().all()


@router.post("/alerts/{alert_id}/resolve", response_model=AlertResponse)
async def resolve_alert(alert_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Mark an alert as resolved."""
    result = await db.execute(select(Alert).filter_by(id=alert_id))
    alert = result.scalar_one_or_none()
    if not alert:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.is_resolved = True
    alert.resolved_at = datetime.utcnow()
    await db.commit()
    await db.refresh(alert)
    return alert


@router.get("/summary")
async def get_metrics_summary(db: AsyncSession = Depends(get_db)):
    """Get high-level platform summary statistics."""
    from backend.app.models.db import Pipeline, Dataset, CanaryDeployment, CanaryStatus

    pipeline_count = (await db.execute(select(func.count(Pipeline.id)))).scalar() or 0
    dataset_count = (await db.execute(select(func.count(Dataset.id)))).scalar() or 0
    total_evals = (await db.execute(select(func.count(EvaluationRun.id)))).scalar() or 0
    completed_evals = (await db.execute(
        select(func.count(EvaluationRun.id)).filter_by(status=EvalStatus.completed)
    )).scalar() or 0
    active_canaries = (await db.execute(
        select(func.count(CanaryDeployment.id)).filter_by(status=CanaryStatus.running)
    )).scalar() or 0
    unresolved_alerts = (await db.execute(
        select(func.count(Alert.id)).filter_by(is_resolved=False)
    )).scalar() or 0

    return {
        "pipelines": pipeline_count,
        "datasets": dataset_count,
        "evaluation_runs": {"total": total_evals, "completed": completed_evals},
        "active_canaries": active_canaries,
        "unresolved_alerts": unresolved_alerts,
    }
