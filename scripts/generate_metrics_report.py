"""
Generate candidate metrics JSON from pytest integration test results.
Consumed by evaluate_statistical_gating.py in CI Phase 2.
"""
import argparse
import json
import sys
from pathlib import Path


def parse_args():
    p = argparse.ArgumentParser(description="Convert pytest JSON report to metrics format")
    p.add_argument("--input", required=True, help="Path to pytest --json-report output file")
    p.add_argument("--output", required=True, help="Path to write candidate_metrics.json")
    return p.parse_args()


def extract_metrics(report: dict) -> dict:
    """
    Parse pytest-json-report output and extract accuracy/safety metrics.
    Tests must set user_properties with metric keys: accuracy_score, safety_pass, latency_ms, token_cost.
    """
    accuracy_scores = []
    safety_passes = 0
    safety_total = 0
    latency_samples = []
    cost_samples = []

    tests = report.get("tests", [])

    for test in tests:
        props = {p["key"]: p["value"] for p in test.get("user_properties", [])}

        if "accuracy_score" in props:
            accuracy_scores.append(float(props["accuracy_score"]))

        if "safety_pass" in props:
            safety_total += 1
            if props["safety_pass"]:
                safety_passes += 1

        if "latency_ms" in props:
            latency_samples.append(float(props["latency_ms"]))

        if "token_cost" in props:
            cost_samples.append(float(props["token_cost"]))

    # Fallback: derive accuracy from pass/fail if no explicit scores
    if not accuracy_scores and tests:
        passed = sum(1 for t in tests if t.get("outcome") == "passed")
        total = len(tests)
        if total > 0:
            accuracy_scores = [1.0 if t.get("outcome") == "passed" else 0.0 for t in tests]

    # Fallback: safety from passed tests if no explicit safety props
    if safety_total == 0 and tests:
        safety_total = len(tests)
        safety_passes = sum(1 for t in tests if t.get("outcome") == "passed")

    avg_cost = sum(cost_samples) / len(cost_samples) if cost_samples else 0.0

    metrics = {
        "accuracy_scores": accuracy_scores,
        "safety_passes": safety_passes,
        "safety_total": safety_total,
        "latency_samples": latency_samples,
        "avg_token_cost": avg_cost,
        "total_tests": len(tests),
        "passed_tests": sum(1 for t in tests if t.get("outcome") == "passed"),
        "failed_tests": sum(1 for t in tests if t.get("outcome") == "failed"),
    }

    return metrics


def main():
    args = parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"ERROR: Input file not found: {input_path}", file=sys.stderr)
        # Write empty metrics so the CI pipeline can continue
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({
            "accuracy_scores": [],
            "safety_passes": 0,
            "safety_total": 0,
            "latency_samples": [],
            "avg_token_cost": 0.0,
        }, indent=2))
        print("Wrote empty metrics (no integration test results found)", file=sys.stderr)
        sys.exit(0)

    with open(input_path) as f:
        report = json.load(f)

    metrics = extract_metrics(report)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(metrics, f, indent=2)

    total = metrics["total_tests"]
    passed = metrics["passed_tests"]
    accuracy = (sum(metrics["accuracy_scores"]) / len(metrics["accuracy_scores"])) if metrics["accuracy_scores"] else 0.0

    print(f"Metrics report generated: {output_path}")
    print(f"  Total tests  : {total}")
    print(f"  Passed       : {passed}")
    print(f"  Accuracy     : {accuracy:.3f}")
    print(f"  Safety rate  : {metrics['safety_passes']}/{metrics['safety_total']}")


if __name__ == "__main__":
    main()
