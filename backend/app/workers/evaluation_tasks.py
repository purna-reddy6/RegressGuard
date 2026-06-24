"""
Celery evaluation tasks — async workers for evaluation runs, metrics snapshots,
canary health checks, and automated prompt repair.
"""
import asyncio
from datetime import datetime
from typing import Dict, Any, List, Optional
import uuid

import structlog
from celery import shared_task
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.workers.celery_app import celery_app
from backend.app.services import evaluator as eval_service
from backend.app.services import prompt_repair as repair_service
from backend.app.services import statistical_gating as stat_service

logger = structlog.get_logger()
settings = get_settings()


def get_sync_db():
    """Synchronous DB session for Celery workers."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine(settings.DATABASE_URL_SYNC)
    Session = sessionmaker(bind=engine)
    return Session()


@celery_app.task(name="backend.app.workers.evaluation_tasks.run_evaluation", bind=True)
def run_evaluation(self, run_id: str, judge_provider: Optional[str] = None, judge_model: Optional[str] = None):
    """
    Main async evaluation task — runs full tiered evaluation for a run.
    """
    from backend.app.models.db import (
        EvaluationRun, EvaluationResult, Golden,
        EvalStatus, EvalTier, PipelineVersion
    )

    logger.info("evaluation_task.started", run_id=run_id)
    db = get_sync_db()

    try:
        # Load the run
        run = db.query(EvaluationRun).filter_by(id=run_id).first()
        if not run:
            logger.error("evaluation_task.run_not_found", run_id=run_id)
            return {"error": "Run not found"}

        # Update status to running
        run.status = EvalStatus.running
        run.started_at = datetime.utcnow()
        db.commit()

        # Load golden test cases
        goldens = db.query(Golden).filter_by(dataset_id=run.dataset_id).all()
        if not goldens:
            run.status = EvalStatus.failed
            db.commit()
            return {"error": "No golden cases in dataset"}

        run.total_cases = len(goldens)
        db.commit()

        # Load the pipeline version (for the prompt template + model config)
        version = db.query(PipelineVersion).filter_by(id=run.pipeline_version_id).first()
        if not version:
            run.status = EvalStatus.failed
            db.commit()
            return {"error": "Pipeline version not found"}

        model_config = version.model_configuration or {}
        provider = judge_provider or model_config.get("provider", settings.DEFAULT_JUDGE_PROVIDER)
        model = judge_model or model_config.get("model", settings.DEFAULT_JUDGE_MODEL)

        # Call the LLM for each golden to generate actual outputs, then evaluate
        loop = asyncio.new_event_loop()

        async def generate_and_evaluate():
            from openai import AsyncOpenAI
            results_out = []
            for golden in goldens:
                input_payload = golden.input_payload
                # Support both {"user_message": ...} and {"text": ...} formats
                user_input = (
                    input_payload.get("user_message")
                    or input_payload.get("text")
                    or input_payload.get("input")
                    or str(input_payload)
                )

                # Call the LLM to generate actual output
                actual_output = ""
                try:
                    if provider == "gemini":
                        client = AsyncOpenAI(
                            api_key=settings.GEMINI_API_KEY,
                            base_url=settings.GEMINI_BASE_URL,
                        )
                    elif provider == "openai":
                        client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
                    else:
                        client = None

                    if client:
                        resp = await client.chat.completions.create(
                            model=model,
                            messages=[
                                {"role": "system", "content": version.prompt_template},
                                {"role": "user", "content": user_input},
                            ],
                            temperature=model_config.get("temperature", 0),
                            max_tokens=model_config.get("max_tokens", 512),
                        )
                        actual_output = resp.choices[0].message.content or ""
                except Exception as llm_err:
                    logger.warning("evaluation_task.llm_call_failed", error=str(llm_err))
                    actual_output = ""

                results_out.append({
                    "golden_id": str(golden.id),
                    "input": user_input,
                    "actual_output": actual_output,
                    "expected_output": golden.expected_output,
                    "expected_outcome": golden.expected_outcome,
                })
                
                # Sleep to avoid Google API free-tier rate limits (429 Too Many Requests)
                import time
                time.sleep(15)

            return results_out

        test_cases = loop.run_until_complete(generate_and_evaluate())

        eval_results = loop.run_until_complete(
            eval_service.evaluate_batch(
                test_cases,
                judge_provider=judge_provider,
                judge_model=judge_model,
            )
        )
        loop.close()

        # Store results
        passed = 0
        failed = 0
        total_score = 0.0

        for i, (case, result) in enumerate(zip(test_cases, eval_results)):
            db_result = EvaluationResult(
                id=uuid.uuid4(),
                run_id=uuid.UUID(run_id),
                golden_id=uuid.UUID(case["golden_id"]) if case.get("golden_id") else None,
                passed=result.passed,
                score=result.score,
                tier_used=result.tier.value if result.tier else None,
                actual_output=case.get("actual_output", ""),
                failure_reason=result.failure_reason,
                judge_reasoning=result.judge_reasoning,
                token_level_error_spans=result.token_spans or [],
                details=result.details or {},
            )
            db.add(db_result)

            if result.passed:
                passed += 1
            else:
                failed += 1
            total_score += result.score or 0.0

        # Update run summary
        accuracy = passed / len(eval_results) if eval_results else 0.0
        run.passed_cases = passed
        run.failed_cases = failed
        run.accuracy_score = accuracy
        run.status = EvalStatus.completed
        run.completed_at = datetime.utcnow()
        run.summary_metrics = {
            "accuracy": accuracy,
            "pass_rate": passed / len(eval_results) if eval_results else 0,
            "avg_score": total_score / len(eval_results) if eval_results else 0,
            "total_cases": len(eval_results),
        }

        db.commit()

        logger.info(
            "evaluation_task.completed",
            run_id=run_id,
            accuracy=accuracy,
            passed=passed,
            failed=failed,
        )

        return {
            "run_id": run_id,
            "status": "completed",
            "accuracy": accuracy,
            "passed": passed,
            "failed": failed,
        }

    except Exception as e:
        logger.error("evaluation_task.error", run_id=run_id, error=str(e))
        try:
            from backend.app.models.db import EvalStatus
            run = db.query(EvaluationRun).filter_by(id=run_id).first()
            if run:
                run.status = EvalStatus.failed
                db.commit()
        except Exception:
            pass
        raise
    finally:
        db.close()


@celery_app.task(name="backend.app.workers.evaluation_tasks.run_prompt_repair", bind=True)
def run_prompt_repair(self, job_id: str, max_iterations: int = 5):
    """Async prompt repair task using PRISM + OPRO."""
    from backend.app.models.db import PromptRepairJob, RepairStatus, PipelineVersion, EvaluationResult

    logger.info("repair_task.started", job_id=job_id)
    db = get_sync_db()

    try:
        job = db.query(PromptRepairJob).filter_by(id=job_id).first()
        if not job:
            return {"error": "Job not found"}

        job.status = RepairStatus.generating
        db.commit()

        # Load pipeline version
        version = db.query(PipelineVersion).filter_by(id=job.pipeline_version_id).first()
        if not version:
            job.status = RepairStatus.failed
            db.commit()
            return {"error": "Pipeline version not found"}

        # Load failing results
        failing_results = []
        if job.failing_run_id:
            results = db.query(EvaluationResult).filter_by(
                run_id=job.failing_run_id, passed=False
            ).limit(50).all()
            failing_results = [
                {
                    "input": r.details.get("input", ""),
                    "failure_reason": r.failure_reason,
                    "tier_used": str(r.tier_used),
                    "details": r.details,
                }
                for r in results
            ]

        job.error_summary = repair_service.extract_error_summary(failing_results)
        job.status = RepairStatus.simulating
        db.commit()

        # Load test cases from the golden set linked to the pipeline version
        from backend.app.models.db import Golden, Dataset
        test_cases = []
        if version.pipeline_id:
            goldens = db.query(Golden).join(
                Dataset, Golden.dataset_id == Dataset.id
            ).filter(
                Dataset.pipeline_id == version.pipeline_id
            ).limit(50).all()
            test_cases = [
                {
                    "input": g.input_payload.get("text", str(g.input_payload)),
                    "expected_output": g.expected_output,
                    "expected_outcome": g.expected_outcome,
                }
                for g in goldens
            ]

        # Run repair
        loop = asyncio.new_event_loop()
        repair_result = loop.run_until_complete(
            repair_service.run_prompt_repair(
                current_prompt=version.prompt_template,
                failing_results=failing_results,
                test_cases=test_cases,
                pipeline_config={"model_configuration": version.model_configuration},
                max_iterations=max_iterations,
            )
        )
        loop.close()

        job.candidate_prompts = repair_result.get("all_candidates", [])
        job.iterations = repair_result.get("iterations", 0)
        job.status = RepairStatus.completed if repair_result.get("success") else RepairStatus.failed
        job.winning_prompt = repair_result.get("winning_prompt")
        job.completed_at = datetime.utcnow()
        db.commit()

        return {
            "job_id": job_id,
            "success": repair_result.get("success"),
            "winning_accuracy": repair_result.get("winning_accuracy"),
            "iterations": repair_result.get("iterations"),
        }

    except Exception as e:
        logger.error("repair_task.error", job_id=job_id, error=str(e))
        raise
    finally:
        db.close()


@celery_app.task(name="backend.app.workers.evaluation_tasks.snapshot_metrics")
def snapshot_metrics():
    """Periodic task: compute hourly metrics snapshots from traces hypertable."""
    import statistics
    from sqlalchemy import text as sql_text
    from backend.app.models.db import PipelineVersion
    from backend.app.services.statistical_gating import calculate_psi, calculate_wasserstein

    logger.info("metrics_snapshot.started")
    db = get_sync_db()
    try:
        versions = db.query(PipelineVersion).all()

        for version in versions:
            vid = str(version.id)
            try:
                current = db.execute(sql_text("""
                    SELECT
                        ARRAY_AGG(latency_ms ORDER BY timestamp) AS latency_samples,
                        ARRAY_AGG(token_cost ORDER BY timestamp) AS cost_samples,
                        AVG(CASE WHEN has_safety_violation THEN 0.0 ELSE 1.0 END) AS safety_pass_rate,
                        AVG(CASE WHEN has_schema_violation THEN 1.0 ELSE 0.0 END) AS schema_violation_rate,
                        AVG(CASE WHEN has_tool_error THEN 1.0 ELSE 0.0 END) AS tool_error_rate,
                        SUM(token_cost) AS cost_total,
                        COUNT(*) AS trace_count
                    FROM traces
                    WHERE pipeline_version_id = :vid
                      AND timestamp >= NOW() - INTERVAL '1 hour'
                """), {"vid": vid}).fetchone()

                previous = db.execute(sql_text("""
                    SELECT ARRAY_AGG(latency_ms ORDER BY timestamp) AS latency_samples
                    FROM traces
                    WHERE pipeline_version_id = :vid
                      AND timestamp >= NOW() - INTERVAL '2 hours'
                      AND timestamp <  NOW() - INTERVAL '1 hour'
                """), {"vid": vid}).fetchone()

                if not current or not current.trace_count:
                    continue

                cur_lat = sorted([x for x in (current.latency_samples or []) if x is not None])
                prev_lat = sorted([x for x in (previous.latency_samples or []) if x is not None]) if previous else []

                def percentile(data: list, p: float) -> Optional[float]:
                    if not data:
                        return None
                    idx = int(len(data) * p / 100)
                    return data[min(idx, len(data) - 1)]

                lat_p50 = percentile(cur_lat, 50)
                lat_p95 = percentile(cur_lat, 95)
                psi = calculate_psi(cur_lat, prev_lat) if cur_lat and prev_lat else None
                wasserstein = calculate_wasserstein(cur_lat, prev_lat) if cur_lat and prev_lat else None

                # Latest evaluation accuracy for this version
                eval_row = db.execute(sql_text("""
                    SELECT accuracy_score
                    FROM evaluation_runs
                    WHERE pipeline_version_id = :vid
                      AND status = 'completed'
                    ORDER BY completed_at DESC
                    LIMIT 1
                """), {"vid": vid}).fetchone()
                latest_accuracy = eval_row.accuracy_score if eval_row else None

                db.execute(sql_text("""
                    INSERT INTO metrics_snapshots (
                        pipeline_version_id, snapshot_time, window_minutes,
                        accuracy_p50, latency_p50_ms, latency_p95_ms,
                        token_cost_total, safety_pass_rate, schema_violation_rate,
                        tool_error_rate, psi_score, wasserstein_distance, trace_count
                    ) VALUES (
                        :vid, NOW(), 60,
                        :accuracy, :lat_p50, :lat_p95,
                        :cost_total, :safety, :schema_viol,
                        :tool_err, :psi, :wass, :count
                    )
                """), {
                    "vid": vid,
                    "accuracy": latest_accuracy,
                    "lat_p50": lat_p50,
                    "lat_p95": lat_p95,
                    "cost_total": current.cost_total,
                    "safety": current.safety_pass_rate,
                    "schema_viol": current.schema_violation_rate,
                    "tool_err": current.tool_error_rate,
                    "psi": psi,
                    "wass": wasserstein,
                    "count": current.trace_count,
                })
                db.commit()

                logger.info(
                    "metrics_snapshot.version_done",
                    version_id=vid, psi=psi, wasserstein=wasserstein,
                    lat_p50=lat_p50, lat_p95=lat_p95,
                )

            except Exception as e:
                logger.warning("metrics_snapshot.version_error", version_id=vid, error=str(e))
                db.rollback()

    finally:
        db.close()
    logger.info("metrics_snapshot.completed")


@celery_app.task(name="backend.app.workers.evaluation_tasks.check_canary_deployments")
def check_canary_deployments():
    """Periodic task: check canary deployment health and auto-rollback if needed."""
    from backend.app.models.db import CanaryDeployment, CanaryStatus

    logger.info("canary_check.started")
    db = get_sync_db()

    try:
        active = db.query(CanaryDeployment).filter_by(status=CanaryStatus.running).all()
        for deployment in active:
            thresholds = deployment.metrics_thresholds or {}
            live = deployment.live_metrics or {}

            # Check if metrics breach thresholds
            rollback_reasons = []
            if live.get("accuracy", 1.0) < thresholds.get("min_accuracy", 0.85):
                rollback_reasons.append(f"Accuracy {live['accuracy']:.2%} below min {thresholds['min_accuracy']:.2%}")
            if live.get("safety", 1.0) < thresholds.get("min_safety", 0.95):
                rollback_reasons.append(f"Safety {live['safety']:.2%} below min {thresholds['min_safety']:.2%}")

            if rollback_reasons:
                deployment.status = CanaryStatus.rolled_back
                deployment.rollback_reason = "; ".join(rollback_reasons)
                deployment.resolved_at = datetime.utcnow()
                logger.warning("canary.rollback", deployment_id=str(deployment.id), reasons=rollback_reasons)

        db.commit()
    finally:
        db.close()
    logger.info("canary_check.completed")
