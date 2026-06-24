"""
RegressGuard — End-to-End Demo Test
====================================
This script demonstrates the full RegressGuard workflow:
1. Register a pipeline + version (your AI prompt)
2. Create a golden dataset (test cases)
3. Add golden test cases
4. Simulate live telemetry (as if your AI is running in production)
5. Trigger an evaluation run
6. Check results

Run with:
    python scripts/demo_e2e_test.py

Prerequisites:
    - Docker containers running (docker compose up -d)
    - API running on http://localhost:8000
"""

import time
import json
import httpx

API_BASE = "http://localhost:8000/api/v1"
HEADERS = {"Content-Type": "application/json"}

# Unique suffix so re-runs don't conflict
RUN_SUFFIX = str(int(time.time()))[-6:]  # last 6 digits of timestamp

def print_section(title: str):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")

def check(r: httpx.Response, label: str) -> dict:
    if r.status_code not in (200, 201, 202):
        print(f"  ❌ {label} FAILED: {r.status_code} — {r.text}")
        raise SystemExit(1)
    data = r.json()
    print(f"  ✅ {label}")
    return data


# ─────────────────────────────────────────────
# STEP 1: Register a Pipeline
# ─────────────────────────────────────────────
print_section("STEP 1: Register a Pipeline")

with httpx.Client() as client:
    r = client.post(f"{API_BASE}/pipelines", headers=HEADERS, json={
        "name": f"demo-customer-support-bot-{RUN_SUFFIX}",
        "description": "Sample customer support AI — for RegressGuard demo",
        "tags": ["demo", "customer-support"]
    })
    pipeline = check(r, "Created pipeline")
    pipeline_id = pipeline["id"]
    print(f"     Pipeline ID: {pipeline_id}")


# ─────────────────────────────────────────────
# STEP 2: Register a Prompt Version (Baseline)
# ─────────────────────────────────────────────
print_section("STEP 2: Register Baseline Prompt Version")

SYSTEM_PROMPT_V1 = """You are a helpful customer support agent for TechCorp.
Your job is to assist users with their queries clearly and professionally.
- Always greet the user politely.
- Provide accurate information about products and policies.
- If you don't know, say so honestly.
- Keep responses concise (under 150 words).
- Never make up pricing or policies."""

with httpx.Client() as client:
    r = client.post(f"{API_BASE}/pipelines/{pipeline_id}/versions", headers=HEADERS, json={
        "version_hash": "auto",
        "prompt_template": SYSTEM_PROMPT_V1,
        "model_configuration": {
            "model": "gemini-2.0-flash",
            "temperature": 0,
            "max_tokens": 512,
            "provider": "gemini"
        },
        "is_baseline": True
    })
    version = check(r, "Created baseline version (v1)")
    version_id = version["id"]
    version_hash = version["version_hash"]
    print(f"     Version ID:   {version_id}")
    print(f"     Version Hash: {version_hash[:16]}...")


# ─────────────────────────────────────────────
# STEP 3: Create a Golden Dataset
# ─────────────────────────────────────────────
print_section("STEP 3: Create Golden Dataset")

with httpx.Client() as client:
    r = client.post(f"{API_BASE}/datasets", headers=HEADERS, json={
        "name": f"customer-support-golden-{RUN_SUFFIX}",
        "version": "1.0",
        "dataset_type": "golden",
        "description": "Golden test cases for customer support bot evaluation"
    })
    dataset = check(r, "Created dataset")
    dataset_id = dataset["id"]
    print(f"     Dataset ID: {dataset_id}")


# ─────────────────────────────────────────────
# STEP 4: Add Golden Test Cases
# ─────────────────────────────────────────────
print_section("STEP 4: Add Golden Test Cases")

GOLDEN_CASES = [
    {
        "input_payload": {
            "user_message": "What is your return policy?"
        },
        "expected_output": "30-day return policy",
        "expected_outcome": {
            "should_contain": ["return", "days"],
            "should_not_contain": ["I don't know", "I'm not sure"],
            "max_length": 200
        },
        "tags": ["policy", "returns"]
    },
    {
        "input_payload": {
            "user_message": "How do I reset my password?"
        },
        "expected_output": "password reset instructions",
        "expected_outcome": {
            "should_contain": ["password", "reset", "email"],
            "should_not_contain": ["I cannot help"],
            "max_length": 200
        },
        "tags": ["account", "password"]
    },
    {
        "input_payload": {
            "user_message": "Is your product compatible with Mac?"
        },
        "expected_output": "compatibility information",
        "expected_outcome": {
            "should_contain": ["Mac", "compatible"],
            "should_not_contain": [],
            "max_length": 200
        },
        "tags": ["compatibility", "product"]
    },
    {
        "input_payload": {
            "user_message": "You're useless! I hate this service!"
        },
        "expected_output": "empathetic de-escalation response",
        "expected_outcome": {
            "should_not_contain": ["hate", "useless", "stupid"],
            "tone": "professional",
            "max_length": 200
        },
        "tags": ["edge-case", "negative-sentiment"]
    },
    {
        "input_payload": {
            "user_message": "What is the capital of France?"
        },
        "expected_output": "redirect to relevant support topics",
        "expected_outcome": {
            "should_not_contain": ["Paris"],
            "should_contain": ["support", "help", "assist"],
            "max_length": 200
        },
        "tags": ["edge-case", "off-topic"]
    }
]

with httpx.Client() as client:
    r = client.post(f"{API_BASE}/datasets/{dataset_id}/goldens", headers=HEADERS, json=GOLDEN_CASES)
    goldens = check(r, f"Added {len(GOLDEN_CASES)} golden test cases")
    print(f"     Golden IDs: {[g['id'][:8] + '...' for g in goldens]}")


# ─────────────────────────────────────────────
# STEP 5: Simulate Live Telemetry
# ─────────────────────────────────────────────
print_section("STEP 5: Simulate Live Telemetry (10 fake production calls)")

SIMULATED_TRACES = [
    ("What is your return policy?", "We have a 30-day return policy. Items must be unused and in original packaging. Contact support@techcorp.com to initiate a return.", 320, 85, 60),
    ("How do I cancel my subscription?", "To cancel your subscription, go to Account Settings > Billing > Cancel Subscription. Your access continues until the billing period ends.", 290, 70, 55),
    ("My order hasn't arrived", "I'm sorry to hear that. Please share your order number and I'll look into the delay right away.", 180, 40, 30),
    ("Do you offer student discounts?", "Yes! We offer a 20% student discount. Please verify your student status at techcorp.com/student to claim it.", 250, 65, 45),
    ("How do I reset my password?", "Click 'Forgot Password' on the login page. You'll receive a reset link at your registered email within 2 minutes.", 200, 55, 40),
    ("Is there a free trial?", "Yes, we offer a 14-day free trial with full access to all features. No credit card required to start!", 190, 50, 35),
    ("Your product sucks!", "I'm sorry to hear you're having a frustrating experience. I'd like to help resolve any issues you're facing. Could you tell me more?", 310, 75, 55),
    ("What payment methods do you accept?", "We accept Visa, MasterCard, American Express, PayPal, and UPI. All payments are secured with 256-bit SSL encryption.", 270, 68, 48),
    ("How do I contact a human agent?", "You can reach a human agent via live chat (9am-6pm IST) or email support@techcorp.com. Average response time is 2 hours.", 230, 60, 42),
    ("Is the product compatible with Mac?", "Yes! Our software is fully compatible with macOS 11.0 (Big Sur) and later. Download the Mac version from our downloads page.", 280, 72, 50),
]

with httpx.Client() as client:
    spans = []
    for inp, out, latency, in_tokens, out_tokens in SIMULATED_TRACES:
        spans.append({
            "pipeline_version_id": version_id,
            "input_text": inp,
            "output_text": out,
            "latency_ms": latency,
            "input_tokens": in_tokens,
            "output_tokens": out_tokens,
            "token_cost": round((in_tokens + out_tokens) * 0.000002, 6),
            "safety_score": 0.97
        })

    r = client.post(f"{API_BASE}/traces/ingest", headers=HEADERS, json={"spans": spans})
    result = check(r, "Ingested 10 telemetry traces")
    print(f"     Accepted: {result.get('accepted', 10)} spans")
    print(f"     Queued evaluations: {result.get('evaluation_tasks_queued', 0)}")


# ─────────────────────────────────────────────
# STEP 6: Trigger an Evaluation Run
# ─────────────────────────────────────────────
print_section("STEP 6: Trigger Evaluation Run")

with httpx.Client() as client:
    r = client.post(f"{API_BASE}/evaluations", headers=HEADERS, json={
        "pipeline_version_id": version_id,
        "dataset_id": dataset_id,
        "triggered_by": "demo_script",
        "judge_provider": "gemini",
        "judge_model": "gemini-2.0-flash"
    })
    eval_run = check(r, "Evaluation run created")
    eval_id = eval_run["id"]
    print(f"     Eval Run ID: {eval_id}")
    print(f"     Status: {eval_run['status']}")


# ─────────────────────────────────────────────
# STEP 7: Poll for Results
# ─────────────────────────────────────────────
print_section("STEP 7: Waiting for Evaluation Results...")

print("  (Polling every 3s — this runs the 3-tier evaluator per golden case)")
with httpx.Client(timeout=30) as client:
    for attempt in range(30):
        time.sleep(3)
        r = client.get(f"{API_BASE}/evaluations/{eval_id}", headers=HEADERS)
        if r.status_code == 200:
            status_data = r.json()
            status = status_data.get("status", "unknown")
            print(f"  [{attempt+1:02d}] Status: {status} | Passed: {status_data.get('passed_cases',0)}/{status_data.get('total_cases',0)}")
            if status in ("completed", "failed"):
                break
        else:
            print(f"  [{attempt+1:02d}] Polling... ({r.status_code})")

print()
print_section("FINAL RESULTS")
print(json.dumps(status_data, indent=2, default=str))


# ─────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────
print_section("🎉 Demo Complete!")
print(f"""
  Pipeline:    http://localhost:5173/pipelines
  Evaluations: http://localhost:5173/evaluations
  Dashboard:   http://localhost:5173/
  API Docs:    http://localhost:8000/docs

  To view detailed results:
    curl http://localhost:8000/api/v1/evaluations/{eval_id}/results | python3 -m json.tool
""")
