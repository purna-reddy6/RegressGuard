import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, Boolean, Float, Integer,
    DateTime, ForeignKey, Enum as SAEnum, UniqueConstraint, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from backend.app.core.database import Base
import enum


class DatasetType(str, enum.Enum):
    golden = "golden"
    edge_case = "edge_case"
    adversarial = "adversarial"
    synthetic = "synthetic"


class EvalStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class EvalTier(str, enum.Enum):
    deterministic = "deterministic"
    local_classifier = "local_classifier"
    llm_judge = "llm_judge"


class CanaryStatus(str, enum.Enum):
    running = "running"
    promoted = "promoted"
    rolled_back = "rolled_back"
    failed = "failed"


class RepairStatus(str, enum.Enum):
    analyzing = "analyzing"
    generating = "generating"
    simulating = "simulating"
    completed = "completed"
    failed = "failed"


class AlertSeverity(str, enum.Enum):
    info = "info"
    warning = "warning"
    critical = "critical"


class AlertType(str, enum.Enum):
    safety_regression = "safety_regression"
    accuracy_drop = "accuracy_drop"
    latency_spike = "latency_spike"
    cost_spike = "cost_spike"
    distribution_shift = "distribution_shift"
    schema_violation = "schema_violation"


# ─────────────────────────────────────────────
# Pipeline & Versions
# ─────────────────────────────────────────────

class Pipeline(Base):
    __tablename__ = "pipelines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False, unique=True)
    description = Column(Text)
    tags = Column(JSONB, default=list)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    versions = relationship("PipelineVersion", back_populates="pipeline", cascade="all, delete-orphan")


class PipelineVersion(Base):
    __tablename__ = "pipeline_versions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pipeline_id = Column(UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE"))
    version_hash = Column(String(64), nullable=False)
    prompt_template = Column(Text, nullable=False)
    model_configuration = Column(JSONB, nullable=False)
    is_baseline = Column(Boolean, default=False)
    is_canary = Column(Boolean, default=False)
    deployed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    pipeline = relationship("Pipeline", back_populates="versions")
    evaluation_runs = relationship("EvaluationRun", back_populates="pipeline_version")

    __table_args__ = (
        UniqueConstraint("pipeline_id", "version_hash", name="uniq_pipeline_version"),
    )


# ─────────────────────────────────────────────
# Datasets & Goldens
# ─────────────────────────────────────────────

class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    version = Column(String(50), nullable=False)
    dataset_type = Column(SAEnum(DatasetType, name="dataset_type", create_type=False), nullable=False, default=DatasetType.golden)
    description = Column(Text)
    tags = Column(JSONB, default=list)
    extra_metadata = Column(JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    goldens = relationship("Golden", back_populates="dataset", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("name", "version", name="uniq_dataset_version"),
    )


class Golden(Base):
    __tablename__ = "goldens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id = Column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"))
    input_payload = Column(JSONB, nullable=False)
    expected_output = Column(Text)
    expected_outcome = Column(JSONB)
    tags = Column(JSONB, default=list)
    source = Column(String(100), default="manual")
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    dataset = relationship("Dataset", back_populates="goldens")
    evaluation_results = relationship("EvaluationResult", back_populates="golden")


# ─────────────────────────────────────────────
# Evaluations
# ─────────────────────────────────────────────

class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pipeline_version_id = Column(UUID(as_uuid=True), ForeignKey("pipeline_versions.id", ondelete="SET NULL"))
    dataset_id = Column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="SET NULL"))
    status = Column(SAEnum(EvalStatus, name="eval_status", create_type=False), nullable=False, default=EvalStatus.pending)
    total_cases = Column(Integer, default=0)
    passed_cases = Column(Integer, default=0)
    failed_cases = Column(Integer, default=0)
    accuracy_score = Column(Float)
    safety_score = Column(Float)
    avg_latency_ms = Column(Float)
    avg_token_cost = Column(Float)
    summary_metrics = Column(JSONB, default=dict)
    triggered_by = Column(String(100), default="manual")
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))

    pipeline_version = relationship("PipelineVersion", back_populates="evaluation_runs")
    results = relationship("EvaluationResult", back_populates="run", cascade="all, delete-orphan")


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id = Column(UUID(as_uuid=True), ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    golden_id = Column(UUID(as_uuid=True), ForeignKey("goldens.id", ondelete="SET NULL"))
    passed = Column(Boolean, nullable=False)
    score = Column(Float)
    tier_used = Column(SAEnum(EvalTier, name="eval_tier", create_type=False))
    actual_output = Column(Text)
    failure_reason = Column(Text)
    judge_reasoning = Column(Text)
    token_level_error_spans = Column(JSONB)
    details = Column(JSONB, default=dict)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    run = relationship("EvaluationRun", back_populates="results")
    golden = relationship("Golden", back_populates="evaluation_results")


# ─────────────────────────────────────────────
# Canary Deployments
# ─────────────────────────────────────────────

class CanaryDeployment(Base):
    __tablename__ = "canary_deployments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    canary_version_hash = Column(String(64), nullable=False)
    baseline_version_hash = Column(String(64), nullable=False)
    status = Column(SAEnum(CanaryStatus, name="canary_status", create_type=False), nullable=False, default=CanaryStatus.running)
    metrics_thresholds = Column(JSONB, nullable=False)
    live_metrics = Column(JSONB, default=dict)
    rollback_reason = Column(Text)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    resolved_at = Column(DateTime(timezone=True))


# ─────────────────────────────────────────────
# Prompt Repair Jobs
# ─────────────────────────────────────────────

class PromptRepairJob(Base):
    __tablename__ = "prompt_repair_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pipeline_version_id = Column(UUID(as_uuid=True), ForeignKey("pipeline_versions.id", ondelete="CASCADE"))
    failing_run_id = Column(UUID(as_uuid=True), ForeignKey("evaluation_runs.id", ondelete="SET NULL"))
    status = Column(SAEnum(RepairStatus, name="repair_status", create_type=False), nullable=False, default=RepairStatus.analyzing)
    error_summary = Column(Text)
    candidate_prompts = Column(JSONB, default=list)
    winning_prompt = Column(Text)
    iterations = Column(Integer, default=0)
    git_commit_hash = Column(String(64))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    completed_at = Column(DateTime(timezone=True))


# ─────────────────────────────────────────────
# Alerts
# ─────────────────────────────────────────────

class Alert(Base):
    __tablename__ = "alerts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pipeline_version_id = Column(UUID(as_uuid=True), ForeignKey("pipeline_versions.id", ondelete="CASCADE"))
    alert_type = Column(SAEnum(AlertType, name="alert_type", create_type=False), nullable=False)
    severity = Column(SAEnum(AlertSeverity, name="alert_severity", create_type=False), nullable=False, default=AlertSeverity.warning)
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    metric_value = Column(Float)
    threshold_value = Column(Float)
    is_resolved = Column(Boolean, default=False)
    resolved_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
