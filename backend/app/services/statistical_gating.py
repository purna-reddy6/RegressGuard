"""
Statistical Gating Engine
Implements Welch's t-test and z-test for CI/CD release gating
per the design document specifications.
"""
import math
from typing import List, Optional, Dict, Tuple
from dataclasses import dataclass
from enum import IntEnum
import numpy as np
from scipy import stats
import structlog

from backend.app.core.config import get_settings

logger = structlog.get_logger()
settings = get_settings()


class ExitCode(IntEnum):
    """CI exit codes as defined in the design document."""
    PASSED = 0
    FAILED_METRIC_DROP = 2
    WARNING_NON_BLOCKING = 3
    RUNTIME_EXCEPTION = 6
    UNKNOWN_FAILURE = 7


@dataclass
class GatingResult:
    passed: bool
    exit_code: ExitCode
    metric: str
    candidate_mean: float
    baseline_mean: float
    p_value: float
    t_statistic: float
    recommendation: str
    is_warning: bool = False


@dataclass
class FullGatingReport:
    overall_passed: bool
    exit_code: ExitCode
    results: List[GatingResult]
    summary: str


def welchs_t_test(
    candidate_scores: List[float],
    baseline_scores: List[float],
    metric_name: str,
    alpha: float = None,
    higher_is_better: bool = True,
) -> GatingResult:
    """
    Welch's t-test for continuous metric scores.
    Tests if candidate is statistically significantly worse than baseline.
    """
    alpha = alpha or settings.STAT_GATE_ALPHA

    if len(candidate_scores) < 2 or len(baseline_scores) < 2:
        return GatingResult(
            passed=True,
            exit_code=ExitCode.WARNING_NON_BLOCKING,
            metric=metric_name,
            candidate_mean=float(np.mean(candidate_scores)) if candidate_scores else 0.0,
            baseline_mean=float(np.mean(baseline_scores)) if baseline_scores else 0.0,
            p_value=1.0,
            t_statistic=0.0,
            recommendation=f"Insufficient samples for {metric_name} — skipping gate",
            is_warning=True,
        )

    cand_arr = np.array(candidate_scores)
    base_arr = np.array(baseline_scores)

    cand_mean = float(np.mean(cand_arr))
    base_mean = float(np.mean(base_arr))

    # One-sided Welch's t-test: is candidate worse than baseline?
    if higher_is_better:
        # H0: candidate >= baseline  →  H1: candidate < baseline
        t_stat, p_two_sided = stats.ttest_ind(cand_arr, base_arr, equal_var=False)
        p_value = p_two_sided / 2 if t_stat < 0 else 1 - p_two_sided / 2
        is_regression = (cand_mean < base_mean) and (p_value < alpha)
    else:
        # Latency/cost: lower is better
        # H0: candidate <= baseline  →  H1: candidate > baseline
        t_stat, p_two_sided = stats.ttest_ind(cand_arr, base_arr, equal_var=False)
        p_value = p_two_sided / 2 if t_stat > 0 else 1 - p_two_sided / 2
        is_regression = (cand_mean > base_mean) and (p_value < alpha)

    if is_regression:
        delta_pct = abs((cand_mean - base_mean) / base_mean * 100) if base_mean != 0 else 0
        return GatingResult(
            passed=False,
            exit_code=ExitCode.FAILED_METRIC_DROP,
            metric=metric_name,
            candidate_mean=cand_mean,
            baseline_mean=base_mean,
            p_value=p_value,
            t_statistic=float(t_stat),
            recommendation=(
                f"BLOCK: {metric_name} regressed {delta_pct:.1f}% "
                f"(p={p_value:.4f} < α={alpha})"
            ),
        )

    return GatingResult(
        passed=True,
        exit_code=ExitCode.PASSED,
        metric=metric_name,
        candidate_mean=cand_mean,
        baseline_mean=base_mean,
        p_value=float(p_value),
        t_statistic=float(t_stat),
        recommendation=f"PASS: {metric_name} not significantly worse (p={p_value:.4f})",
    )


def z_test_binary(
    candidate_successes: int,
    candidate_total: int,
    baseline_successes: int,
    baseline_total: int,
    metric_name: str,
    alpha: float = None,
) -> GatingResult:
    """
    Z-test for binary success rate metrics (pass/fail).
    Tests if candidate success rate is statistically lower than baseline.
    """
    alpha = alpha or settings.STAT_GATE_ALPHA

    if candidate_total == 0 or baseline_total == 0:
        return GatingResult(
            passed=True,
            exit_code=ExitCode.WARNING_NON_BLOCKING,
            metric=metric_name,
            candidate_mean=0.0,
            baseline_mean=0.0,
            p_value=1.0,
            t_statistic=0.0,
            recommendation=f"No data for {metric_name} z-test — skipping gate",
            is_warning=True,
        )

    p_cand = candidate_successes / candidate_total
    p_base = baseline_successes / baseline_total

    # Pooled proportion for z-test
    p_pool = (candidate_successes + baseline_successes) / (candidate_total + baseline_total)
    se = math.sqrt(p_pool * (1 - p_pool) * (1 / candidate_total + 1 / baseline_total))

    if se == 0:
        z_stat = 0.0
        p_value = 1.0
    else:
        z_stat = (p_cand - p_base) / se
        # One-sided: is candidate significantly worse?
        p_value = float(stats.norm.cdf(z_stat))

    is_regression = (p_cand < p_base) and (p_value < alpha)

    if is_regression:
        delta_pct = abs((p_cand - p_base) / p_base * 100) if p_base > 0 else 0
        return GatingResult(
            passed=False,
            exit_code=ExitCode.FAILED_METRIC_DROP,
            metric=metric_name,
            candidate_mean=p_cand,
            baseline_mean=p_base,
            p_value=p_value,
            t_statistic=z_stat,
            recommendation=(
                f"BLOCK: {metric_name} success rate dropped {delta_pct:.1f}% "
                f"(z={z_stat:.3f}, p={p_value:.4f} < α={alpha})"
            ),
        )

    return GatingResult(
        passed=True,
        exit_code=ExitCode.PASSED,
        metric=metric_name,
        candidate_mean=p_cand,
        baseline_mean=p_base,
        p_value=p_value,
        t_statistic=z_stat,
        recommendation=f"PASS: {metric_name} success rate acceptable (p={p_value:.4f})",
    )


def calculate_psi(
    production_dist: List[float],
    reference_dist: List[float],
    n_bins: int = 10,
) -> float:
    """
    Population Stability Index (PSI) for distribution shift detection.
    PSI > 0.2 triggers alert for significant distribution shift.
    """
    if not production_dist or not reference_dist:
        return 0.0

    prod = np.array(production_dist)
    ref = np.array(reference_dist)

    # Create bins based on reference distribution
    bins = np.percentile(ref, np.linspace(0, 100, n_bins + 1))
    bins[0] = -np.inf
    bins[-1] = np.inf

    prod_counts, _ = np.histogram(prod, bins=bins)
    ref_counts, _ = np.histogram(ref, bins=bins)

    # Add small epsilon to avoid division by zero
    eps = 1e-6
    prod_pct = (prod_counts + eps) / (len(prod) + eps * n_bins)
    ref_pct = (ref_counts + eps) / (len(ref) + eps * n_bins)

    psi = float(np.sum((prod_pct - ref_pct) * np.log(prod_pct / ref_pct)))
    return psi


def calculate_wasserstein(
    production_dist: List[float],
    reference_dist: List[float],
) -> float:
    """
    Wasserstein-1 (Earth Mover's) Distance for continuous distributions.
    Used for latency and cost regression monitoring.
    """
    if not production_dist or not reference_dist:
        return 0.0
    return float(stats.wasserstein_distance(production_dist, reference_dist))


def run_full_gating(
    candidate_metrics: Dict,
    baseline_metrics: Dict,
    thresholds: Optional[Dict] = None,
) -> FullGatingReport:
    """
    Run complete statistical gating analysis for a release candidate.
    Returns a FullGatingReport with all metric results.
    """
    results = []
    thresholds = thresholds or {}

    alpha = settings.STAT_GATE_ALPHA

    # 1. Accuracy gating (Welch's t-test)
    if "accuracy_scores" in candidate_metrics and "accuracy_scores" in baseline_metrics:
        result = welchs_t_test(
            candidate_scores=candidate_metrics["accuracy_scores"],
            baseline_scores=baseline_metrics["accuracy_scores"],
            metric_name="accuracy",
            alpha=alpha,
            higher_is_better=True,
        )
        results.append(result)

    # 2. Safety gating (z-test on pass rate)
    if "safety_passes" in candidate_metrics:
        result = z_test_binary(
            candidate_successes=candidate_metrics.get("safety_passes", 0),
            candidate_total=candidate_metrics.get("safety_total", 1),
            baseline_successes=baseline_metrics.get("safety_passes", 0),
            baseline_total=baseline_metrics.get("safety_total", 1),
            metric_name="safety_pass_rate",
            alpha=alpha,
        )
        results.append(result)

    # 3. Latency gating (Welch's t-test, lower is better)
    if "latency_samples" in candidate_metrics and "latency_samples" in baseline_metrics:
        result = welchs_t_test(
            candidate_scores=candidate_metrics["latency_samples"],
            baseline_scores=baseline_metrics["latency_samples"],
            metric_name="p95_latency_ms",
            alpha=alpha,
            higher_is_better=False,
        )
        results.append(result)

    # 4. Cost threshold check
    if "avg_token_cost" in candidate_metrics and "avg_token_cost" in baseline_metrics:
        cost_delta = candidate_metrics["avg_token_cost"] - baseline_metrics["avg_token_cost"]
        max_delta = thresholds.get("max_cost_delta", settings.STAT_GATE_MAX_COST_DELTA)
        cost_ok = cost_delta <= max_delta
        results.append(GatingResult(
            passed=cost_ok,
            exit_code=ExitCode.PASSED if cost_ok else ExitCode.FAILED_METRIC_DROP,
            metric="token_cost_delta",
            candidate_mean=candidate_metrics["avg_token_cost"],
            baseline_mean=baseline_metrics["avg_token_cost"],
            p_value=1.0,
            t_statistic=0.0,
            recommendation=(
                f"PASS: Cost delta {cost_delta:.4f} within threshold"
                if cost_ok
                else f"BLOCK: Cost delta {cost_delta:.4f} exceeds max {max_delta}"
            ),
        ))

    # Determine overall result
    failures = [r for r in results if not r.passed and not r.is_warning]
    warnings = [r for r in results if r.is_warning]

    if failures:
        overall_exit = ExitCode.FAILED_METRIC_DROP
        overall_passed = False
        summary = f"BLOCKED: {len(failures)} metric(s) failed gating. {'; '.join(r.recommendation for r in failures)}"
    elif warnings:
        overall_exit = ExitCode.WARNING_NON_BLOCKING
        overall_passed = True
        summary = f"WARNING: Passed with {len(warnings)} non-blocking warning(s)."
    else:
        overall_exit = ExitCode.PASSED
        overall_passed = True
        summary = "PASSED: All metrics within acceptable bounds."

    logger.info(
        "statistical_gating.complete",
        passed=overall_passed,
        exit_code=overall_exit,
        n_metrics=len(results),
    )

    return FullGatingReport(
        overall_passed=overall_passed,
        exit_code=overall_exit,
        results=results,
        summary=summary,
    )
