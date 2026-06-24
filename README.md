# RegressGuard

**RegressGuard** is a production-grade AI Model Regression Detection System. It is designed to act as an automated "gatekeeper" for LLM prompts and model versions, ensuring that any changes to your AI systems do not degrade performance, hallucinate, or violate safety guidelines before they reach production.

![RegressGuard Dashboard Dashboard](frontend/public/favicon.svg)

---

## 🚀 Key Features

- **3-Tier AI Evaluator**
  1. **Syntax Validator:** Fast, deterministic checks (regex, JSON schemas, keyword inclusion).
  2. **Semantic Similarity:** Vector-based checks (Qdrant) to ensure outputs semantically match golden expected responses.
  3. **LLM-as-a-Judge:** Advanced evaluation using large models (Gemini, OpenAI, Anthropic) to grade tone, factuality, and nuance.
- **Statistical Gating & Drift Detection:** Automatically blocks deployments if P50 latency spikes by 200ms or if accuracy drops below 85% using PSI and Wasserstein metrics.
- **Automated Prompt Repair (PRISM + OPRO):** If an evaluation fails, background workers automatically generate candidate prompts to fix the regressions, evaluate them, and propose the winning prompt.
- **Canary Deployments:** Safely roll out new prompt versions with live telemetry monitoring and auto-rollback capabilities.
- **Real-time Telemetry Processing:** High-throughput async ingestion via Kafka (Redpanda) to monitor live traffic without slowing down the application.

---

## 🏗️ Architecture Stack

- **Backend Framework:** FastAPI (Python 3.11)
- **Frontend Framework:** React 18 + Vite + TailwindCSS + Recharts
- **Database:** PostgreSQL (with AsyncPG & TimescaleDB for time-series traces)
- **Vector Database:** Qdrant (for Semantic Evaluator)
- **Message Broker:** Redpanda (Kafka-compatible) for streaming telemetry
- **Task Queue:** Celery + Redis for asynchronous evaluations and automated prompt repair
- **LLM Integrations:** Native support for Google Gemini, OpenAI, Anthropic, and Ollama.

---

## 🛠️ Prerequisites

To run this project locally, you need:
1. **Docker & Docker Compose** (OrbStack or Docker Desktop)
2. **Node.js** (v18+)
3. **Python** (v3.10+)

---

## 🏁 Quickstart Guide

### 1. Configure the Environment
Clone the repository and set up your environment variables:
```bash
cp .env.example .env
```
Open `.env` and add your LLM API keys (e.g., `GEMINI_API_KEY`). *Note: The free tier of Gemini has strict rate limits. For heavy evaluations, use a paid tier or an OpenAI API key.*

### 2. Start the Backend Infrastructure
We use Docker Compose to spin up the database, vector DB, Kafka, Redis, FastAPI, and Celery workers.
```bash
docker compose up -d
```
You can verify the containers are running with `docker ps`. The FastAPI docs will be available at `http://localhost:8000/docs`.

### 3. Start the Frontend Dashboard
Open a new terminal tab and start the React UI:
```bash
cd frontend
npm install
npm run dev
```
The dashboard is now accessible at **`http://localhost:5173`**.

---

## 🧪 Running the End-to-End Demo

RegressGuard includes a simulation script to demonstrate a full lifecycle (creating a pipeline, adding golden test cases, simulating live traffic, and triggering an evaluation run).

First, create a local Python virtual environment and install the dependencies:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r pyproject.toml  # Or use poetry: poetry install
```

Then, run the demo:
```bash
python scripts/demo_e2e_test.py
```
*Note: The script has a built-in 15-second delay to help mitigate LLM rate-limiting on free-tier API accounts.*

Check your dashboard at `http://localhost:5173` to see the pipelines, live traces, and evaluation results populate!

---

## 📖 Integrating with Your App

To protect your real AI application with RegressGuard:

1. **Send Telemetry:** Every time your app answers a user, send an asynchronous POST request to RegressGuard:
   ```json
   POST http://localhost:8000/api/v1/traces/ingest
   {
       "spans": [{
           "pipeline_version_id": "YOUR_UUID",
           "input_text": "How do I reset my password?",
           "output_text": "Click the reset link in your email.",
           "latency_ms": 1200,
           "input_tokens": 50,
           "output_tokens": 100
       }]
   }
   ```
2. **Create Test Cases:** In the RegressGuard UI, create a "Golden Dataset" and define test cases mapping user inputs to required outcomes (e.g., "must contain the word 'reset'").
3. **Run Evaluations before Deploying:** Whenever you change your prompt template, use RegressGuard to run an evaluation against your Golden Dataset. RegressGuard will block the update if it breaks old test cases!

---

## 🛡️ CI/CD Integration

RegressGuard includes a `.github/workflows/regression_gate.yml` file. You can run automated schema validations and trigger full LLM regression evaluations directly from your GitHub Actions on every Pull Request.

---

## 🤝 Contributing

- **Backend code** is in `backend/app/`
- **Frontend code** is in `frontend/src/`
- **Database Migrations** are in `backend/migrations/`
- **Background Tasks** are in `backend/app/workers/`

Make sure to run `flake8` and `black` on backend code before committing.
