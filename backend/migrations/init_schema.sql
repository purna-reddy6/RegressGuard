-- =====================================================
-- RegressGuard — PostgreSQL + TimescaleDB Schema
-- =====================================================

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;

-- ─────────────────────────────────────────────
-- CORE: Pipelines & Versions
-- ─────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS pipelines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL UNIQUE,
    description TEXT,
    tags JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pipeline_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_id UUID REFERENCES pipelines(id) ON DELETE CASCADE,
    version_hash VARCHAR(64) NOT NULL,
    prompt_template TEXT NOT NULL,
    model_configuration JSONB NOT NULL,
    is_baseline BOOLEAN DEFAULT FALSE,
    is_canary BOOLEAN DEFAULT FALSE,
    deployed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uniq_pipeline_version UNIQUE (pipeline_id, version_hash)
);

CREATE INDEX idx_pipeline_versions_pipeline ON pipeline_versions(pipeline_id);
CREATE INDEX idx_pipeline_versions_hash ON pipeline_versions(version_hash);

-- ─────────────────────────────────────────────
-- DATASETS: Golden, Edge-Case, Adversarial
-- ─────────────────────────────────────────────

CREATE TYPE dataset_type AS ENUM ('golden', 'edge_case', 'adversarial', 'synthetic');

CREATE TABLE IF NOT EXISTS datasets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    version VARCHAR(50) NOT NULL,
    dataset_type dataset_type NOT NULL DEFAULT 'golden',
    description TEXT,
    tags JSONB DEFAULT '[]'::jsonb,
    extra_metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uniq_dataset_version UNIQUE (name, version)
);

CREATE TABLE IF NOT EXISTS goldens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_id UUID REFERENCES datasets(id) ON DELETE CASCADE,
    input_payload JSONB NOT NULL,
    expected_output TEXT,
    expected_outcome JSONB,
    tags JSONB DEFAULT '[]'::jsonb,
    source VARCHAR(100) DEFAULT 'manual',  -- manual | synthetic | production_failure
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_goldens_dataset ON goldens(dataset_id);
CREATE INDEX idx_goldens_source ON goldens(source);

-- ─────────────────────────────────────────────
-- TELEMETRY: OpenTelemetry Spans (TimescaleDB)
-- ─────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS traces (
    id UUID DEFAULT gen_random_uuid(),
    pipeline_version_id UUID REFERENCES pipeline_versions(id) ON DELETE SET NULL,
    trace_id VARCHAR(64),
    span_id VARCHAR(32),
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    input_text TEXT,
    output_text TEXT,
    span_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    latency_ms FLOAT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    token_cost FLOAT,
    safety_score FLOAT,
    has_schema_violation BOOLEAN DEFAULT FALSE,
    has_safety_violation BOOLEAN DEFAULT FALSE,
    has_tool_error BOOLEAN DEFAULT FALSE,
    PRIMARY KEY (id, timestamp)
);

-- Convert to TimescaleDB hypertable
SELECT create_hypertable('traces', 'timestamp', if_not_exists => TRUE);

-- Create indexes for time-series queries
CREATE INDEX idx_traces_pipeline ON traces(pipeline_version_id, timestamp DESC);
CREATE INDEX idx_traces_timestamp ON traces(timestamp DESC);
CREATE INDEX idx_traces_violations ON traces(has_safety_violation, has_schema_violation, timestamp DESC);

-- ─────────────────────────────────────────────
-- EVALUATIONS
-- ─────────────────────────────────────────────

CREATE TYPE eval_status AS ENUM ('pending', 'running', 'completed', 'failed', 'cancelled');
CREATE TYPE eval_tier AS ENUM ('deterministic', 'local_classifier', 'llm_judge');

CREATE TABLE IF NOT EXISTS evaluation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_version_id UUID REFERENCES pipeline_versions(id) ON DELETE SET NULL,
    dataset_id UUID REFERENCES datasets(id) ON DELETE SET NULL,
    status eval_status NOT NULL DEFAULT 'pending',
    total_cases INTEGER DEFAULT 0,
    passed_cases INTEGER DEFAULT 0,
    failed_cases INTEGER DEFAULT 0,
    accuracy_score FLOAT,
    safety_score FLOAT,
    avg_latency_ms FLOAT,
    avg_token_cost FLOAT,
    summary_metrics JSONB DEFAULT '{}'::jsonb,
    triggered_by VARCHAR(100) DEFAULT 'manual',  -- manual | ci | canary | repair
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE
);

CREATE TABLE IF NOT EXISTS evaluation_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID REFERENCES evaluation_runs(id) ON DELETE CASCADE,
    golden_id UUID REFERENCES goldens(id) ON DELETE SET NULL,
    passed BOOLEAN NOT NULL,
    score FLOAT,
    tier_used eval_tier,
    actual_output TEXT,
    failure_reason TEXT,
    judge_reasoning TEXT,
    token_level_error_spans JSONB,
    details JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_eval_results_run ON evaluation_results(run_id);
CREATE INDEX idx_eval_results_passed ON evaluation_results(run_id, passed);

-- ─────────────────────────────────────────────
-- CANARY DEPLOYMENTS
-- ─────────────────────────────────────────────

CREATE TYPE canary_status AS ENUM ('running', 'promoted', 'rolled_back', 'failed');

CREATE TABLE IF NOT EXISTS canary_deployments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    canary_version_hash VARCHAR(64) NOT NULL,
    baseline_version_hash VARCHAR(64) NOT NULL,
    status canary_status NOT NULL DEFAULT 'running',
    metrics_thresholds JSONB NOT NULL,
    live_metrics JSONB DEFAULT '{}'::jsonb,
    rollback_reason TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP WITH TIME ZONE
);

-- ─────────────────────────────────────────────
-- PROMPT REPAIR JOBS (PRISM + OPRO)
-- ─────────────────────────────────────────────

CREATE TYPE repair_status AS ENUM ('analyzing', 'generating', 'simulating', 'completed', 'failed');

CREATE TABLE IF NOT EXISTS prompt_repair_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_version_id UUID REFERENCES pipeline_versions(id) ON DELETE CASCADE,
    failing_run_id UUID REFERENCES evaluation_runs(id) ON DELETE SET NULL,
    status repair_status NOT NULL DEFAULT 'analyzing',
    error_summary TEXT,
    candidate_prompts JSONB DEFAULT '[]'::jsonb,  -- array of {prompt, score} objects
    winning_prompt TEXT,
    iterations INTEGER DEFAULT 0,
    git_commit_hash VARCHAR(64),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP WITH TIME ZONE
);

-- ─────────────────────────────────────────────
-- METRICS SNAPSHOTS (TimescaleDB)
-- ─────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS metrics_snapshots (
    id UUID DEFAULT gen_random_uuid(),
    pipeline_version_id UUID REFERENCES pipeline_versions(id) ON DELETE SET NULL,
    snapshot_time TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    window_minutes INTEGER DEFAULT 60,
    accuracy_p50 FLOAT,
    accuracy_p95 FLOAT,
    latency_p50_ms FLOAT,
    latency_p95_ms FLOAT,
    token_cost_total FLOAT,
    safety_pass_rate FLOAT,
    schema_violation_rate FLOAT,
    tool_error_rate FLOAT,
    psi_score FLOAT,
    wasserstein_distance FLOAT,
    trace_count INTEGER DEFAULT 0,
    PRIMARY KEY (id, snapshot_time)
);

SELECT create_hypertable('metrics_snapshots', 'snapshot_time', if_not_exists => TRUE);
CREATE INDEX idx_metrics_pipeline ON metrics_snapshots(pipeline_version_id, snapshot_time DESC);

-- ─────────────────────────────────────────────
-- ALERTS
-- ─────────────────────────────────────────────

CREATE TYPE alert_severity AS ENUM ('info', 'warning', 'critical');
CREATE TYPE alert_type AS ENUM ('safety_regression', 'accuracy_drop', 'latency_spike', 'cost_spike', 'distribution_shift', 'schema_violation');

CREATE TABLE IF NOT EXISTS alerts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_version_id UUID REFERENCES pipeline_versions(id) ON DELETE CASCADE,
    alert_type alert_type NOT NULL,
    severity alert_severity NOT NULL DEFAULT 'warning',
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    metric_value FLOAT,
    threshold_value FLOAT,
    is_resolved BOOLEAN DEFAULT FALSE,
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_alerts_pipeline ON alerts(pipeline_version_id, created_at DESC);
CREATE INDEX idx_alerts_unresolved ON alerts(is_resolved, created_at DESC);

-- ─────────────────────────────────────────────
-- TRIGGER: auto-update updated_at
-- ─────────────────────────────────────────────

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_pipelines_updated_at
    BEFORE UPDATE ON pipelines
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
