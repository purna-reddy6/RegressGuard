from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from backend.app.core.config import get_settings
import structlog

logger = structlog.get_logger()
settings = get_settings()


class Base(DeclarativeBase):
    pass


engine = create_async_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    echo=settings.APP_DEBUG,
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


async def get_db() -> AsyncSession:
    """FastAPI dependency — yields a database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db():
    """Initialize database connection (call on startup)."""
    logger.info("database.init", url=settings.DATABASE_URL.split("@")[-1])
    async with engine.begin() as conn:
        # Tables are created via SQL migration, not ORM create_all
        pass


async def close_db():
    """Dispose engine connection pool (call on shutdown)."""
    await engine.dispose()
    logger.info("database.closed")
