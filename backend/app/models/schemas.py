from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Any, Dict
from datetime import datetime
from uuid import UUID
from enum import Enum


# ─────────────────────────────────────────────
# Shared / Common
# ─────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str
    version: str
    services: Dict[str, str]


# ─────────────────────────────────────────────
# Pipelines
# ─────────────────────────────────────────────

class PipelineCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    tags: List[str] = []


class PipelineVersionCreate(BaseModel):
    version_hash: str = Field(default="auto", max_length=64)
    prompt_template: str = Field(..., min_length=1)
    model_configuration: Dict[str, Any]
    is_baseline: bool = False


class PipelineVersionResponse(BaseModel):
    id: UUID
    pipeline_id: UUID
    version_hash: str
    prompt_template: str
    model_configuration: Dict[str, Any]
    is_baseline: bool
    is_canary: bool
    deployed_at: Optional[datetime]
    created_at: datetime

    model_config = {"from_attributes": True}


class PipelineResponse(BaseModel):
    id: UUID
    name: str
    description: Optional[str]
    tags: List[str]
    created_at: datetime
    updated_at: datetime
    versions: List[PipelineVersionResponse] = []

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────
# Datasets & Goldens
# ─────────────────────────────────────────────

class DatasetTypeEnum(str, Enum):
    golden = "golden"
    edge_case = "edge_case"
    adversarial = "adversarial"
    synthetic = "synthetic"


class DatasetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    version: str = Field(..., min_length=1, max_length=50)
    dataset_type: DatasetTypeEnum = DatasetTypeEnum.golden
    description: Optional[str] = None
    tags: List[str] = []


class GoldenCreate(BaseModel):
    input_payload: Dict[str, Any]
    expected_output: Optional[str] = None
    expected_outcome: Optional[Dict[str, Any]] = None
    tags: List[str] = []
    source: str = "manual"


class GoldenResponse(BaseModel):
    id: UUID
    dataset_id: UUID
    input_payload: Dict[str, Any]
    expected_output: Optional[str]
    expected_outcome: Optional[Dict[str, Any]]
    tags: List[str]
    source: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DatasetResponse(BaseModel):
    id: UUID
    name: str
    version: str
    dataset_type: DatasetTypeEnum
    description: Optional[str]
    tags: List[str]
    extra_metadata: Dict[str, Any] = {}
    created_at: datetime
    golden_count: int = 0

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────
# Telemetry / Traces
# ─────────────────────────────────────────────

class SpanIngest(BaseModel):
    pipeline_version_id: Optional[UUID] = None
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    input_text: Optional[str] = None
    output_text: Optional[str] = None
    span_data: Dict[str, Any] = {}
    latency_ms: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    token_cost: Optional[float] = None
    safety_score: Optional[float] = None


class BatchSpanIngest(BaseModel):
    spans: List[SpanIngest] = Field(..., min_length=1, max_length=1000)


class IngestResponse(BaseModel):
    accepted: int
    rejected: int
    violations_detected: int
    evaluation_tasks_queued: int


# ─────────────────────────────────────────────
# Evaluations
# ─────────────────────────────────────────────

class EvalStatusEnum(str, Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class EvalTierEnum(str, Enum):
    deterministic = "deterministic"
    local_classifier = "local_classifier"
    llm_judge = "llm_judge"


class EvaluationRunCreate(BaseModel):
    pipeline_version_id: UUID
    dataset_id: UUID
    triggered_by: str = "manual"
    judge_provider: Optional[str] = None  # override default
    judge_model: Optional[str] = None


class EvaluationResultResponse(BaseModel):
    id: UUID
    golden_id: Optional[UUID]
    passed: bool
    score: Optional[float]
    tier_used: Optional[EvalTierEnum]
    actual_output: Optional[str]
    failure_reason: Optional[str]
    judge_reasoning: Optional[str]
    details: Dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class EvaluationRunResponse(BaseModel):
    id: UUID
    pipeline_version_id: Optional[UUID]
    dataset_id: Optional[UUID]
    status: EvalStatusEnum
    total_cases: int
    passed_cases: int
    failed_cases: int
    accuracy_score: Optional[float]
    safety_score: Optional[float]
    avg_latency_ms: Optional[float]
    avg_token_cost: Optional[float]
    summary_metrics: Dict[str, Any]
    triggered_by: str
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────
# Canary
# ─────────────────────────────────────────────

class MetricsThresholds(BaseModel):
    min_accuracy: float = Field(..., ge=0.0, le=1.0)
    min_safety: float = Field(..., ge=0.0, le=1.0)
    max_p95_latency_ms: int = Field(..., ge=0)
    max_cost_delta: float


class CanaryPromotionRequest(BaseModel):
    canary_version_hash: str = Field(..., min_length=8, max_length=64)
    baseline_version_hash: str = Field(..., min_length=8, max_length=64)
    metrics_thresholds: MetricsThresholds


class CanaryStatusEnum(str, Enum):
    running = "running"
    promoted = "promoted"
    rolled_back = "rolled_back"
    failed = "failed"


class CanaryDeploymentResponse(BaseModel):
    id: UUID
    canary_version_hash: str
    baseline_version_hash: str
    status: CanaryStatusEnum
    metrics_thresholds: Dict[str, Any]
    live_metrics: Dict[str, Any]
    rollback_reason: Optional[str]
    created_at: datetime
    resolved_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────
# Metrics & Dashboard
# ─────────────────────────────────────────────

class DashboardMetrics(BaseModel):
    pipeline_version_id: Optional[UUID]
    time_window_hours: int = 24
    accuracy_p50: Optional[float]
    accuracy_p95: Optional[float]
    latency_p50_ms: Optional[float]
    latency_p95_ms: Optional[float]
    token_cost_total: Optional[float]
    safety_pass_rate: Optional[float]
    schema_violation_rate: Optional[float]
    tool_error_rate: Optional[float]
    psi_score: Optional[float]
    wasserstein_distance: Optional[float]
    trace_count: int
    active_alerts: int
    recent_evaluations: List[Dict[str, Any]]


class StatisticalGatingResult(BaseModel):
    passed: bool
    p_value: float
    t_statistic: float
    candidate_mean: float
    baseline_mean: float
    metric: str
    recommendation: str


# ─────────────────────────────────────────────
# Prompt Repair
# ─────────────────────────────────────────────

class RepairTriggerRequest(BaseModel):
    pipeline_version_id: UUID
    failing_run_id: UUID
    max_iterations: int = Field(default=5, ge=1, le=20)


class RepairStatusEnum(str, Enum):
    analyzing = "analyzing"
    generating = "generating"
    simulating = "simulating"
    completed = "completed"
    failed = "failed"


class RepairJobResponse(BaseModel):
    id: UUID
    pipeline_version_id: UUID
    failing_run_id: Optional[UUID]
    status: RepairStatusEnum
    error_summary: Optional[str]
    iterations: int
    winning_prompt: Optional[str]
    git_commit_hash: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ─────────────────────────────────────────────
# Synthetic Generation
# ─────────────────────────────────────────────

class SyntheticGenerationRequest(BaseModel):
    pipeline_version_id: UUID
    target_dataset_id: UUID
    n_cases: int = Field(default=20, ge=1, le=500)
    generation_mode: str = Field(default="semantic_synthesizer")  # semantic_synthesizer | conversation_simulator
    seed_input: Optional[str] = None


# ─────────────────────────────────────────────
# Alerts
# ─────────────────────────────────────────────

class AlertResponse(BaseModel):
    id: UUID
    pipeline_version_id: Optional[UUID]
    alert_type: str
    severity: str
    title: str
    message: str
    metric_value: Optional[float]
    threshold_value: Optional[float]
    is_resolved: bool
    created_at: datetime

    model_config = {"from_attributes": True}
