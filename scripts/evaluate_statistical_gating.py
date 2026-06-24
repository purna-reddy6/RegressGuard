#!/usr/bin/env python3
"""
Statistical Gating Script for CI/CD
Implements the design document's gating architecture with proper exit codes.

Exit Codes:
  0 — Passed
  2 — Failed: Metric assertion dropped below significance floor
  3 — Warning: Non-blocking variance detected
  6 — Failed: Evaluation runtime system exception
  7 — Unknown failure
"""
import sys
import json
import argparse
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.app.services.statistical_gating import run_full_gating, ExitCode


def load_json(filepath: str) -> dict:
    """Load JSON metrics file."""
    try:
        return json.loads(Path(filepath).read_text())
    except Exception as e:
        print(f"ERROR: Failed to load {filepath}: {e}")
        sys.exit(int(ExitCode.RUNTIME_EXCEPTION))


def print_report(report) -> None:
    """Print gating report in CI-friendly format."""
    print("\n" + "=" * 70)
    print("REGRESSGUARD STATISTICAL GATING REPORT")
    print("=" * 70)

    status_icon = "✅" if report.overall_passed else "❌"
    print(f"\n{status_icon} OVERALL: {report.summary}")
    print(f"   Exit Code: {int(report.exit_code)}")

    print("\nMetric Results:")
    print("-" * 70)

    for result in report.results:
        icon = "✅" if result.passed else ("⚠️ " if result.is_warning else "❌")
        print(f"{icon} [{result.metric}]")
        print(f"   Candidate: {result.candidate_mean:.4f}")
        print(f"   Baseline:  {result.baseline_mean:.4f}")
        if result.p_value < 1.0:
            print(f"   p-value:   {result.p_value:.4f}")
            print(f"   statistic: {result.t_statistic:.4f}")
        print(f"   → {result.recommendation}")
        print()

    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="RegressGuard Statistical Gating CI Script")
    parser.add_argument("--baseline", required=True, help="Path to baseline metrics JSON")
    parser.add_argument("--candidate", required=True, help="Path to candidate metrics JSON")
    parser.add_argument("--thresholds", help="Path to custom thresholds JSON (optional)")
    parser.add_argument("--alpha", type=float, default=0.05, help="Statistical significance level")
    args = parser.parse_args()

    print(f"RegressGuard Statistical Gating v0.1.0")
    print(f"Baseline:  {args.baseline}")
    print(f"Candidate: {args.candidate}")
    print(f"Alpha:     {args.alpha}")

    try:
        baseline = load_json(args.baseline)
        candidate = load_json(args.candidate)
        thresholds = load_json(args.thresholds) if args.thresholds else {}

        report = run_full_gating(
            candidate_metrics=candidate,
            baseline_metrics=baseline,
            thresholds=thresholds,
        )

        print_report(report)

        # Write summary for GitHub Actions
        summary_path = Path("reports/gating_summary.json")
        summary_path.parent.mkdir(exist_ok=True)
        summary_data = {
            "passed": report.overall_passed,
            "exit_code": int(report.exit_code),
            "summary": report.summary,
            "results": [
                {
                    "metric": r.metric,
                    "passed": r.passed,
                    "candidate_mean": r.candidate_mean,
                    "baseline_mean": r.baseline_mean,
                    "p_value": r.p_value,
                    "recommendation": r.recommendation,
                }
                for r in report.results
            ],
        }
        summary_path.write_text(json.dumps(summary_data, indent=2))
        print(f"\nSummary written to: {summary_path}")

        sys.exit(int(report.exit_code))

    except SystemExit:
        raise
    except Exception as e:
        print(f"\nFATAL ERROR: {e}")
        sys.exit(int(ExitCode.RUNTIME_EXCEPTION))


if __name__ == "__main__":
    main()
