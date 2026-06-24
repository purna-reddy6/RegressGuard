"""Traces ingestion API — POST /v1/traces/ingest"""
import json
import uuid
from datetime import datetime
from typing import List
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, insert

import structlog

from backend.app.core.database import get_db
from backend.app.models.schemas import BatchSpanIngest, IngestResponse, SpanIngest
from backend.app.services.kafka_consumer import analyze_span

logger = structlog.get_logger()
router = APIRouter()


@router.post("/ingest", response_model=IngestResponse, summary="Ingest OpenTelemetry spans")
async def ingest_traces(
    payload: BatchSpanIngest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Ingest a batch of OpenTelemetry spans from your AI pipelines.
    Each span is analyzed for violations and stored in TimescaleDB.
    Violating spans are routed to the evaluation queue.
    """
    accepted = 0
    rejected = 0
    violations_detected = 0
    tasks_queued = 0

    for span in payload.spans:
        try:
            span_dict = span.model_dump()
            span_dict["timestamp"] = datetime.utcnow().isoformat()

            # Run deterministic anomaly detection
            analysis = analyze_span(span_dict)

            # Insert into TimescaleDB traces table
            await db.execute(
                insert_trace_sql(span, analysis)
            )

            accepted += 1

            if analysis["has_violations"]:
                violations_detected += 1
                # Queue for evaluation (background task)
                background_tasks.add_task(
                    queue_violation_evaluation,
                    span=span_dict,
                    violations=analysis["violations"],
                )
                tasks_queued += 1

        except Exception as e:
            logger.error("trace_ingest.error", error=str(e))
            rejected += 1

    await db.commit()

    logger.info(
        "trace_ingest.complete",
        accepted=accepted,
        rejected=rejected,
        violations=violations_detected,
        queued=tasks_queued,
    )

    return IngestResponse(
        accepted=accepted,
        rejected=rejected,
        violations_detected=violations_detected,
        evaluation_tasks_queued=tasks_queued,
    )


def insert_trace_sql(span: SpanIngest, analysis: dict):
    """Build raw SQL insert for TimescaleDB hypertable."""
    from sqlalchemy import text
    return text("""
        INSERT INTO traces (
            id, pipeline_version_id, trace_id, span_id, timestamp,
            input_text, output_text, span_data, latency_ms,
            input_tokens, output_tokens, token_cost, safety_score,
            has_schema_violation, has_safety_violation, has_tool_error
        ) VALUES (
            gen_random_uuid(), :pipeline_version_id, :trace_id, :span_id, NOW(),
            :input_text, :output_text, :span_data::jsonb, :latency_ms,
            :input_tokens, :output_tokens, :token_cost, :safety_score,
            :has_schema_violation, :has_safety_violation, :has_tool_error
        )
    """).bindparams(
        pipeline_version_id=str(span.pipeline_version_id) if span.pipeline_version_id else None,
        trace_id=span.trace_id,
        span_id=span.span_id,
        input_text=span.input_text,
        output_text=span.output_text,
        span_data=json.dumps(span.span_data) if span.span_data is not None else "{}",
        latency_ms=span.latency_ms,
        input_tokens=span.input_tokens,
        output_tokens=span.output_tokens,
        token_cost=span.token_cost,
        safety_score=span.safety_score,
        has_schema_violation=any(v["type"] == "schema_violation" for v in analysis["violations"]),
        has_safety_violation=any(v["type"] == "safety_violation" for v in analysis["violations"]),
        has_tool_error=any(v["type"] == "tool_error" for v in analysis["violations"]),
    )


async def queue_violation_evaluation(span: dict, violations: list):
    """Background task: publish violation to Kafka evaluation queue."""
    try:
        from backend.app.services.kafka_consumer import publish_trace
        span["violations"] = violations
        publish_trace(span)
    except Exception as e:
        logger.error("violation_queue.error", error=str(e))
