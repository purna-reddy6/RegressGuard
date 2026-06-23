"""
RegressGuard FastAPI Application
Production-grade AI Model Regression Detection System
"""
import time
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.core.config import get_settings
from backend.app.core.database import init_db, close_db

# API Routers
from backend.app.api.v1 import (
    traces, evaluations, datasets, pipelines, canary, metrics, repairs
)

logger = structlog.get_logger()
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle."""
    logger.info("regressguard.starting", env=settings.APP_ENV, version="0.1.0")
    await init_db()

    # Initialize Qdrant collection
    try:
        from backend.app.services.qdrant_service import get_qdrant_service
        qdrant = get_qdrant_service()
        await qdrant.ensure_collection()
        logger.info("qdrant.initialized")
    except Exception as e:
        logger.warning("qdrant.init_failed", error=str(e))

    yield

    # Shutdown
    await close_db()
    logger.info("regressguard.stopped")


app = FastAPI(
    title="RegressGuard",
    description=(
        "Production-grade AI Model Regression Detection System. "
        "Detects, diagnoses, and mitigates regressions in LLM/AI pipelines "
        "using statistical gating, multi-tier evaluation, and PRISM+OPRO automated repair."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# ─────────────────────────────────────────────
# Middleware
# ─────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_timing_middleware(request: Request, call_next):
    """Add request timing to all responses."""
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Process-Time-Ms"] = f"{duration_ms:.2f}"
    if duration_ms > 1000:
        logger.warning("slow_request", path=request.url.path, duration_ms=duration_ms)
    return response


# ─────────────────────────────────────────────
# Exception Handlers
# ─────────────────────────────────────────────

@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": str(exc)},
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.error("unhandled_exception", path=request.url.path, error=str(exc))
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


# ─────────────────────────────────────────────
# Health Check
# ─────────────────────────────────────────────

@app.get("/health", tags=["System"])
async def health_check():
    """System health check endpoint."""
    services = {}

    # Check PostgreSQL
    try:
        from backend.app.core.database import AsyncSessionLocal
        from sqlalchemy import text
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
        services["postgres"] = "healthy"
    except Exception as e:
        services["postgres"] = f"unhealthy: {e}"

    # Check Redis
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.REDIS_URL)
        await r.ping()
        await r.close()
        services["redis"] = "healthy"
    except Exception as e:
        services["redis"] = f"unhealthy: {e}"

    # Check Qdrant
    try:
        from qdrant_client import AsyncQdrantClient
        client = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
        await client.get_collections()
        services["qdrant"] = "healthy"
    except Exception as e:
        services["qdrant"] = f"unhealthy: {e}"

    all_healthy = all("healthy" in v for v in services.values())

    return {
        "status": "healthy" if all_healthy else "degraded",
        "version": "0.1.0",
        "env": settings.APP_ENV,
        "services": services,
    }


@app.get("/", tags=["System"])
async def root():
    """Root endpoint — API info."""
    return {
        "name": "RegressGuard",
        "version": "0.1.0",
        "description": "AI Model Regression Detection System",
        "docs": "/docs",
        "health": "/health",
    }


# ─────────────────────────────────────────────
# API Routes
# ─────────────────────────────────────────────

API_V1 = "/api/v1"

app.include_router(traces.router, prefix=f"{API_V1}/traces", tags=["Telemetry"])
app.include_router(pipelines.router, prefix=f"{API_V1}/pipelines", tags=["Pipelines"])
app.include_router(datasets.router, prefix=f"{API_V1}/datasets", tags=["Datasets"])
app.include_router(evaluations.router, prefix=f"{API_V1}/evaluations", tags=["Evaluations"])
app.include_router(canary.router, prefix=f"{API_V1}/canary", tags=["Canary"])
app.include_router(metrics.router, prefix=f"{API_V1}/metrics", tags=["Metrics"])
app.include_router(repairs.router, prefix=f"{API_V1}/repairs", tags=["Prompt Repair"])
