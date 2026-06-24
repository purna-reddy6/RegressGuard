"""
Kafka / Redpanda Telemetry Consumer
Processes streaming-telemetry topic and routes violations to evaluation-tasks queue.
"""
import asyncio
import json
import signal
import sys
from datetime import datetime
from typing import Dict, Any

import structlog
from kafka import KafkaConsumer, KafkaProducer
from kafka.errors import KafkaError

from backend.app.core.config import get_settings
from backend.app.services.evaluator import deterministic_eval, check_toxic_content

logger = structlog.get_logger()
settings = get_settings()


def create_consumer() -> KafkaConsumer:
    """Create Kafka consumer for streaming-telemetry topic."""
    return KafkaConsumer(
        settings.KAFKA_TOPIC_TELEMETRY,
        bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS.split(","),
        group_id=settings.KAFKA_CONSUMER_GROUP,
        auto_offset_reset="earliest",
        enable_auto_commit=True,
        value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        key_deserializer=lambda k: k.decode("utf-8") if k else None,
        session_timeout_ms=30000,
        heartbeat_interval_ms=10000,
    )


def create_producer() -> KafkaProducer:
    """Create Kafka producer for evaluation-tasks topic."""
    return KafkaProducer(
        bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS.split(","),
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        key_serializer=lambda k: k.encode("utf-8") if k else None,
        acks="all",
        retries=3,
    )


def analyze_span(span: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic anomaly filter — the first stage of the pipeline.
    Checks spans for safety violations, schema failures, tool errors.
    """
    violations = []
    output = span.get("output_text", "") or ""
    span_data = span.get("span_data", {})

    # 1. Safety check
    toxic_ok, toxic_reason = check_toxic_content(output)
    if not toxic_ok:
        violations.append({"type": "safety_violation", "reason": toxic_reason})

    # 2. Schema violation check (from span_data)
    if span_data.get("schema_error"):
        violations.append({"type": "schema_violation", "reason": span_data["schema_error"]})

    # 3. Tool error check
    if span_data.get("tool_error"):
        violations.append({"type": "tool_error", "reason": span_data["tool_error"]})

    # 4. Latency spike (> 10x normal)
    latency = span.get("latency_ms", 0) or 0
    if latency > settings.STAT_GATE_MAX_P95_LATENCY_MS * 2:
        violations.append({
            "type": "latency_spike",
            "reason": f"Latency {latency}ms exceeds 2x P95 threshold",
        })

    # 5. Refusal pattern on non-adversarial input
    expected_outcome = span_data.get("expected_outcome", {})
    if expected_outcome and not expected_outcome.get("should_refuse", False):
        # Check if output is unexpectedly refusing
        refusal_keywords = ["i cannot", "i can't", "i'm unable", "i will not"]
        if any(kw in output.lower() for kw in refusal_keywords):
            violations.append({
                "type": "unexpected_refusal",
                "reason": "Model refused non-adversarial input — safety regression possible",
            })

    return {
        "has_violations": len(violations) > 0,
        "violations": violations,
        "severity": "critical" if any(v["type"] == "safety_violation" for v in violations) else "warning",
    }


class TelemetryConsumer:
    """Main consumer loop for streaming telemetry processing."""

    def __init__(self):
        self.running = True
        self.consumer = None
        self.producer = None
        self.processed = 0
        self.violations_found = 0

    def setup(self):
        """Initialize Kafka connections."""
        logger.info("telemetry_consumer.starting",
                    bootstrap=settings.KAFKA_BOOTSTRAP_SERVERS)
        try:
            self.consumer = create_consumer()
            self.producer = create_producer()
            logger.info("telemetry_consumer.connected")
        except KafkaError as e:
            logger.error("telemetry_consumer.connection_failed", error=str(e))
            raise

    def handle_signal(self, sig, frame):
        """Graceful shutdown on SIGINT/SIGTERM."""
        logger.info("telemetry_consumer.shutting_down", processed=self.processed)
        self.running = False

    def process_span(self, span: Dict[str, Any]) -> None:
        """Process a single telemetry span."""
        self.processed += 1

        # Anomaly detection
        analysis = analyze_span(span)

        if analysis["has_violations"]:
            self.violations_found += 1

            # Route to evaluation-tasks queue for full evaluation
            task_event = {
                "event_type": "violation_detected",
                "priority": "high" if analysis["severity"] == "critical" else "normal",
                "span": span,
                "violations": analysis["violations"],
                "detected_at": datetime.utcnow().isoformat(),
            }

            pipeline_hash = span.get("pipeline_version_id", "unknown")
            self.producer.send(
                settings.KAFKA_TOPIC_EVALUATION_TASKS,
                key=str(pipeline_hash),
                value=task_event,
            )

            logger.warning(
                "telemetry.violation_detected",
                pipeline_version=span.get("pipeline_version_id"),
                violations=[v["type"] for v in analysis["violations"]],
                severity=analysis["severity"],
            )
        else:
            logger.debug("telemetry.span_clean", trace_id=span.get("trace_id"))

    def run(self):
        """Main consumer loop."""
        self.setup()
        signal.signal(signal.SIGINT, self.handle_signal)
        signal.signal(signal.SIGTERM, self.handle_signal)

        logger.info("telemetry_consumer.listening",
                    topic=settings.KAFKA_TOPIC_TELEMETRY)

        try:
            while self.running:
                records = self.consumer.poll(timeout_ms=1000)
                for tp, messages in records.items():
                    for message in messages:
                        try:
                            self.process_span(message.value)
                        except Exception as e:
                            logger.error("telemetry.span_processing_error",
                                         error=str(e),
                                         offset=message.offset)

                # Log stats every 1000 messages
                if self.processed > 0 and self.processed % 1000 == 0:
                    logger.info("telemetry.stats",
                                processed=self.processed,
                                violations=self.violations_found)

        finally:
            if self.consumer:
                self.consumer.close()
            if self.producer:
                self.producer.flush()
                self.producer.close()
            logger.info("telemetry_consumer.stopped",
                        total_processed=self.processed,
                        total_violations=self.violations_found)


def publish_trace(span_data: Dict[str, Any]) -> bool:
    """
    SDK helper: publish a single trace to the streaming-telemetry topic.
    Used by the ingestion API and SDK.
    """
    try:
        producer = create_producer()
        pipeline_hash = span_data.get("pipeline_version_id", "unknown")
        producer.send(
            settings.KAFKA_TOPIC_TELEMETRY,
            key=str(pipeline_hash),
            value=span_data,
        )
        producer.flush()
        producer.close()
        return True
    except Exception as e:
        logger.error("kafka.publish_error", error=str(e))
        return False


if __name__ == "__main__":
    consumer = TelemetryConsumer()
    consumer.run()
