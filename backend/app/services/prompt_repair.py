"""
Automated Prompt Repair Engine
Implements PRISM simulation + Google DeepMind OPRO (Optimization by PROmpting)
for closed-loop automated prompt repair.
"""
import asyncio
import json
import hashlib
from typing import List, Optional, Dict, Tuple
from datetime import datetime

import structlog
from openai import AsyncOpenAI

from backend.app.core.config import get_settings
from backend.app.services.evaluator import evaluate_batch

logger = structlog.get_logger()
settings = get_settings()

N_CANDIDATES = 8  # OPRO generates 8 mutated prompt variants per iteration


# ─────────────────────────────────────────────
# OPRO Meta-Prompt Builder
# ─────────────────────────────────────────────

OPRO_META_TEMPLATE = """You are an expert prompt optimization engine implementing Google DeepMind's OPRO algorithm.

## OPTIMIZATION OBJECTIVE
{objective}

## SYSTEM BEING OPTIMIZED
{system_description}

## ERROR SUMMARY FROM FAILING EVALUATION
{error_summary}

## HISTORICAL PROMPT PERFORMANCE (ranked by accuracy, highest first)
{historical_prompts}

## TRAINING EXEMPLARS (input → expected output pairs)
{exemplars}

## YOUR TASK
Generate exactly {n_candidates} diverse, improved prompt variants that will resolve the identified failures.

REQUIREMENTS for each variant:
- Must address the specific failure modes identified
- Must not regress on the historical successes  
- Use different strategies (e.g., clearer instructions, examples, constraints, restructuring)
- Maintain the overall system intent and safety requirements

Respond in JSON with this exact structure:
{{
  "analysis": "Brief analysis of why current prompts fail",
  "candidates": [
    {{
      "variant_id": 1,
      "strategy": "Brief strategy description",
      "prompt": "The full system prompt text"
    }},
    ...
  ]
}}"""


def build_opro_meta_prompt(
    objective: str,
    system_description: str,
    error_summary: str,
    historical_prompts: List[Dict],  # [{prompt, accuracy_score}]
    exemplars: List[Dict],  # [{input, expected_output}]
    n_candidates: int = N_CANDIDATES,
) -> str:
    """Build the OPRO meta-prompt for candidate generation."""
    # Format historical prompts (top 20, ranked by accuracy)
    sorted_history = sorted(historical_prompts, key=lambda x: x.get("score", 0), reverse=True)[:20]
    history_text = "\n".join([
        f"[Score: {h.get('score', 0):.2%}] {h.get('prompt', '')[:200]}..."
        for i, h in enumerate(sorted_history)
    ]) or "No history available."

    # Format exemplars (max 3)
    exemplar_text = "\n".join([
        f"Input: {ex.get('input', '')}\nExpected: {ex.get('expected_output', '')}"
        for ex in exemplars[:3]
    ]) or "No exemplars available."

    return OPRO_META_TEMPLATE.format(
        objective=objective,
        system_description=system_description,
        error_summary=error_summary,
        historical_prompts=history_text,
        exemplars=exemplar_text,
        n_candidates=n_candidates,
    )


# ─────────────────────────────────────────────
# PRISM Simulation (Platform-Faithful Mock)
# ─────────────────────────────────────────────

async def prism_simulate_candidate(
    candidate_prompt: str,
    test_cases: List[Dict],
    pipeline_config: Dict,
    judge_provider: Optional[str] = None,
    judge_model: Optional[str] = None,
) -> Tuple[float, List[Dict]]:
    """
    PRISM simulation: replay test cases against candidate prompt at temp=0.
    Returns (accuracy_score, detailed_results).
    """
    if not settings.GEMINI_API_KEY and not settings.ANTHROPIC_API_KEY:
        logger.warning("prism.no_llm_provider — using mock simulation")
        return 0.7, []

    client = AsyncOpenAI(
        api_key=settings.GEMINI_API_KEY,
        base_url=settings.GEMINI_BASE_URL,
    )
    results = []

    for case in test_cases:
        input_text = case.get("input", "")
        expected = case.get("expected_output")
        expected_outcome = case.get("expected_outcome", {})

        try:
            # Simulate with candidate prompt at temperature=0
            model_cfg = pipeline_config.get("model_configuration", {})
            response = await client.chat.completions.create(
                model=model_cfg.get("model", "gemini-2.0-flash"),
                messages=[
                    {"role": "system", "content": candidate_prompt},
                    {"role": "user", "content": input_text},
                ],
                temperature=0.0,  # PRISM: deterministic simulation
                max_tokens=model_cfg.get("max_tokens", 1024),
            )
            actual = response.choices[0].message.content
        except Exception as e:
            actual = f"[ERROR: {e}]"

        results.append({
            "input": input_text,
            "actual_output": actual,
            "expected_output": expected,
            "expected_outcome": expected_outcome,
        })

    # Evaluate all results
    eval_results = await evaluate_batch(
        results,
        judge_provider=judge_provider,
        judge_model=judge_model,
    )

    passed = sum(1 for r in eval_results if r.passed)
    accuracy = passed / len(eval_results) if eval_results else 0.0

    detailed = [
        {
            "case_idx": i,
            "passed": r.passed,
            "score": r.score,
            "tier": r.tier,
            "failure_reason": r.failure_reason,
        }
        for i, r in enumerate(eval_results)
    ]

    return accuracy, detailed


# ─────────────────────────────────────────────
# Error Extraction & Semantic Analysis
# ─────────────────────────────────────────────

def extract_error_summary(failing_results: List[Dict]) -> str:
    """
    Analyze failing evaluation results to produce a structured error summary.
    Parses failure transcripts, tool call mismatches, and routing errors.
    """
    failure_categories = {}
    failure_examples = []

    for result in failing_results:
        reason = result.get("failure_reason", "unknown")
        category = result.get("details", {}).get("check", reason)

        failure_categories[category] = failure_categories.get(category, 0) + 1
        if len(failure_examples) < 5:
            failure_examples.append({
                "input": str(result.get("input", ""))[:100],
                "reason": reason,
                "tier": result.get("tier_used", "unknown"),
            })

    summary_parts = [
        f"Total failures: {len(failing_results)}",
        "Failure breakdown: " + ", ".join(
            f"{cat}: {cnt}" for cat, cnt in sorted(failure_categories.items(), key=lambda x: -x[1])
        ),
        "Example failures:",
    ]
    for ex in failure_examples:
        summary_parts.append(
            f"  - Input: '{ex['input']}' → Failed at {ex['tier']}: {ex['reason']}"
        )

    return "\n".join(summary_parts)


# ─────────────────────────────────────────────
# Main Repair Orchestrator
# ─────────────────────────────────────────────

async def run_prompt_repair(
    current_prompt: str,
    failing_results: List[Dict],
    test_cases: List[Dict],
    pipeline_config: Dict,
    historical_prompts: Optional[List[Dict]] = None,
    max_iterations: int = 5,
    on_progress=None,  # callback(iteration, n_candidates, best_accuracy)
) -> Dict:
    """
    Full PRISM + OPRO automated prompt repair cycle.

    Returns:
        {
            "success": bool,
            "winning_prompt": str or None,
            "winning_accuracy": float,
            "iterations": int,
            "all_candidates": List[Dict],
        }
    """
    historical_prompts = historical_prompts or [{"prompt": current_prompt, "score": 0.0}]
    all_candidates = []
    best_prompt = current_prompt
    best_accuracy = 0.0

    client = AsyncOpenAI(
        api_key=settings.GEMINI_API_KEY,
        base_url=settings.GEMINI_BASE_URL,
    )

    # Extract error summary
    error_summary = extract_error_summary(failing_results)

    # Build exemplars from test cases (passing ones if any)
    exemplars = [
        {
            "input": tc.get("input", ""),
            "expected_output": tc.get("expected_output", ""),
        }
        for tc in test_cases[:3]
    ]

    for iteration in range(max_iterations):
        logger.info("prompt_repair.iteration", iteration=iteration + 1, max=max_iterations)

        # Build OPRO meta-prompt
        meta_prompt = build_opro_meta_prompt(
            objective="Achieve 100% pass rate on all evaluation test cases",
            system_description=f"AI pipeline with model: {pipeline_config.get('model_configuration', {}).get('model', 'gemini-2.0-flash')}",
            error_summary=error_summary,
            historical_prompts=historical_prompts,
            exemplars=exemplars,
            n_candidates=N_CANDIDATES,
        )

        # Generate candidates via OPRO
        try:
            response = await client.chat.completions.create(
                model=settings.DEFAULT_JUDGE_MODEL,
                messages=[{"role": "user", "content": meta_prompt}],
                temperature=0.7,  # Diversity in candidates
                response_format={"type": "json_object"},
            )
            opro_output = json.loads(response.choices[0].message.content)
            candidates = opro_output.get("candidates", [])
        except Exception as e:
            logger.error("prompt_repair.opro_error", error=str(e))
            break

        # Simulate candidates in parallel
        simulation_tasks = [
            prism_simulate_candidate(
                candidate_prompt=c.get("prompt", current_prompt),
                test_cases=test_cases,
                pipeline_config=pipeline_config,
            )
            for c in candidates
        ]

        simulation_results = await asyncio.gather(*simulation_tasks, return_exceptions=True)

        # Evaluate candidates
        for i, (candidate, sim_result) in enumerate(zip(candidates, simulation_results)):
            if isinstance(sim_result, Exception):
                continue

            accuracy, details = sim_result
            candidate_record = {
                "iteration": iteration + 1,
                "variant_id": i + 1,
                "strategy": candidate.get("strategy", ""),
                "prompt": candidate.get("prompt", ""),
                "accuracy": accuracy,
                "details": details,
            }
            all_candidates.append(candidate_record)

            # Update historical for OPRO
            historical_prompts.append({"prompt": candidate.get("prompt", ""), "score": accuracy})

            if accuracy > best_accuracy:
                best_accuracy = accuracy
                best_prompt = candidate.get("prompt", "")

            if on_progress:
                on_progress(iteration + 1, len(candidates), best_accuracy)

            # 100% pass — auto-commit!
            if accuracy >= 1.0:
                logger.info("prompt_repair.winner_found", iteration=iteration + 1, accuracy=accuracy)
                return {
                    "success": True,
                    "winning_prompt": best_prompt,
                    "winning_accuracy": best_accuracy,
                    "iterations": iteration + 1,
                    "all_candidates": all_candidates,
                }

    # Best we found (may not be 100%)
    return {
        "success": best_accuracy >= 0.95,  # Accept >= 95% as success
        "winning_prompt": best_prompt if best_accuracy >= 0.95 else None,
        "winning_accuracy": best_accuracy,
        "iterations": max_iterations,
        "all_candidates": all_candidates,
    }
