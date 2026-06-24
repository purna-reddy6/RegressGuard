"""Celery application configuration."""
from celery import Celery
from backend.app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "regressguard",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["backend.app.workers.evaluation_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=600,  # 10 minutes max per task
    task_soft_time_limit=540,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    beat_schedule={
        "snapshot-metrics-hourly": {
            "task": "backend.app.workers.evaluation_tasks.snapshot_metrics",
            "schedule": 3600.0,  # every hour
        },
        "check-canary-health": {
            "task": "backend.app.workers.evaluation_tasks.check_canary_deployments",
            "schedule": 300.0,  # every 5 minutes
        },
    },
)
