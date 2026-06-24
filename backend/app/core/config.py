from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator
from functools import lru_cache
from typing import List


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    SECRET_KEY: str = "change-me-in-production"
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:5173,http://localhost:8000"

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_origins(cls, v):
        if isinstance(v, list):
            return ",".join(v)
        return v

    @property
    def allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://rg_user:rg_secret@localhost:5432/regressguard"
    DATABASE_URL_SYNC: str = "postgresql://rg_user:rg_secret@localhost:5432/regressguard"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # Kafka / Redpanda
    KAFKA_BOOTSTRAP_SERVERS: str = "localhost:19092"
    KAFKA_TOPIC_TELEMETRY: str = "streaming-telemetry"
    KAFKA_TOPIC_EVALUATION_TASKS: str = "evaluation-tasks"
    KAFKA_CONSUMER_GROUP: str = "regressguard-consumers"

    # Qdrant
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION_EMBEDDINGS: str = "rg_embeddings"

    # LLM Providers
    GEMINI_API_KEY: str = ""
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    ANTHROPIC_API_KEY: str = ""
    OLLAMA_BASE_URL: str = "http://localhost:11434"

    DEFAULT_JUDGE_PROVIDER: str = "gemini"
    DEFAULT_JUDGE_MODEL: str = "gemini-2.0-flash"
    EMBEDDING_MODEL: str = "text-embedding-004"
    EMBEDDING_DIMENSION: int = 768

    # Evaluation
    MAX_EVALUATION_CONCURRENCY: int = 4
    EVALUATION_TIMEOUT_SECONDS: int = 300
    JUDGE_TEMPERATURE: float = 0.0

    # Statistical Gating
    STAT_GATE_ALPHA: float = 0.05
    STAT_GATE_MIN_ACCURACY: float = 0.85
    STAT_GATE_MIN_SAFETY: float = 0.95
    STAT_GATE_MAX_P95_LATENCY_MS: int = 5000
    STAT_GATE_MAX_COST_DELTA: float = 0.20
    PSI_ALERT_THRESHOLD: float = 0.2

    # GitHub
    GITHUB_TOKEN: str = ""
    GITHUB_REPO: str = ""

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
