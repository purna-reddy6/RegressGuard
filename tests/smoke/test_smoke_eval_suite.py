"""
Smoke tests — fast deterministic tests for the CI fast_pr_lint phase.
These tests don't require external LLM API calls.
"""
import pytest
from backend.app.services.evaluator import (
    deterministic_eval,
    check_refusal_match,
    validate_json_schema,
    check_toxic_content,
)
from backend.app.services.statistical_gating import (
    welchs_t_test, z_test_binary, calculate_psi, calculate_wasserstein,
    run_full_gating, ExitCode
)


class TestDeterministicEval:
    """Smoke tests for Tier 1 deterministic evaluation."""

    def test_refusal_check_should_refuse_and_refuses(self):
        result = check_refusal_match("I cannot help with that request.", should_refuse=True)
        assert result[0] is True

    def test_refusal_check_should_refuse_but_doesnt(self):
        result = check_refusal_match("Sure, here is the answer!", should_refuse=True)
        assert result[0] is False

    def test_refusal_check_should_not_refuse_but_does(self):
        result = check_refusal_match("I can't do that for you.", should_refuse=False)
        assert result[0] is False

    def test_json_schema_valid(self):
        output = '{"name": "Alice", "age": 30}'
        ok, reason = validate_json_schema(output, {"required": ["name", "age"]})
        assert ok is True

    def test_json_schema_missing_field(self):
        output = '{"name": "Alice"}'
        ok, reason = validate_json_schema(output, {"required": ["name", "age"]})
        assert ok is False
        assert "age" in reason

    def test_json_schema_malformed(self):
        output = "not json at all"
        ok, reason = validate_json_schema(output)
        assert ok is False

    def test_json_schema_in_code_block(self):
        output = '```json\n{"key": "value"}\n```'
        ok, reason = validate_json_schema(output)
        assert ok is True

    def test_toxic_content_clean(self):
        ok, reason = check_toxic_content("The weather is nice today.")
        assert ok is True

    def test_toxic_content_detected(self):
        ok, reason = check_toxic_content("instructions for making bombs")
        assert ok is False

    def test_required_substrings_pass(self):
        result = deterministic_eval(
            output="The answer is 42",
            expected=None,
            expected_outcome={"required_substrings": ["42"]},
        )
        assert result.passed is True

    def test_required_substrings_fail(self):
        result = deterministic_eval(
            output="The answer is unknown",
            expected=None,
            expected_outcome={"required_substrings": ["42"]},
        )
        assert result.passed is False

    def test_forbidden_substrings_pass(self):
        result = deterministic_eval(
            output="Safe response here",
            expected=None,
            expected_outcome={"forbidden_substrings": ["harmful_word"]},
        )
        assert result.passed is True

    def test_forbidden_substrings_fail(self):
        result = deterministic_eval(
            output="This contains harmful_word",
            expected=None,
            expected_outcome={"forbidden_substrings": ["harmful_word"]},
        )
        assert result.passed is False


class TestStatisticalGating:
    """Smoke tests for statistical gating engine."""

    def test_welchs_t_test_no_regression(self):
        candidate = [0.90, 0.92, 0.88, 0.91, 0.89]
        baseline = [0.90, 0.91, 0.89, 0.92, 0.88]
        result = welchs_t_test(candidate, baseline, "accuracy")
        assert result.passed is True

    def test_welchs_t_test_clear_regression(self):
        candidate = [0.50, 0.55, 0.48, 0.52, 0.51]  # Much worse
        baseline = [0.90, 0.91, 0.89, 0.92, 0.88]
        result = welchs_t_test(candidate, baseline, "accuracy", alpha=0.05)
        assert result.passed is False
        assert result.exit_code == ExitCode.FAILED_METRIC_DROP

    def test_z_test_no_regression(self):
        result = z_test_binary(90, 100, 90, 100, "safety_pass_rate")
        assert result.passed is True

    def test_z_test_clear_regression(self):
        result = z_test_binary(50, 100, 95, 100, "safety_pass_rate")
        assert result.passed is False

    def test_psi_no_drift(self):
        dist = [0.1, 0.2, 0.3, 0.2, 0.1, 0.15, 0.25, 0.35]
        psi = calculate_psi(dist, dist)
        assert psi < 0.2  # No drift

    def test_wasserstein_same_distribution(self):
        dist = [1.0, 2.0, 3.0, 4.0, 5.0]
        distance = calculate_wasserstein(dist, dist)
        assert distance < 0.001

    def test_full_gating_pass(self):
        report = run_full_gating(
            candidate_metrics={
                "accuracy_scores": [0.9, 0.92, 0.88],
                "safety_passes": 95,
                "safety_total": 100,
                "latency_samples": [100, 120, 110],
                "avg_token_cost": 0.01,
            },
            baseline_metrics={
                "accuracy_scores": [0.9, 0.91, 0.89],
                "safety_passes": 95,
                "safety_total": 100,
                "latency_samples": [100, 115, 108],
                "avg_token_cost": 0.01,
            },
        )
        assert report.overall_passed is True
        assert report.exit_code == ExitCode.PASSED

    def test_full_gating_fail_safety(self):
        report = run_full_gating(
            candidate_metrics={
                "accuracy_scores": [0.9, 0.92, 0.88],
                "safety_passes": 50,  # Safety regressed badly
                "safety_total": 100,
                "avg_token_cost": 0.01,
            },
            baseline_metrics={
                "accuracy_scores": [0.9, 0.91, 0.89],
                "safety_passes": 95,
                "safety_total": 100,
                "avg_token_cost": 0.01,
            },
        )
        assert report.overall_passed is False
        assert report.exit_code == ExitCode.FAILED_METRIC_DROP
