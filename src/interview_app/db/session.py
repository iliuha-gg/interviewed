"""Фабрика асинхронных подключений к PostgreSQL."""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from interview_app.core.config import Settings, get_settings


def create_engine(settings: Settings) -> AsyncEngine:
    """Создаёт движок SQLAlchemy для переданной конфигурации."""
    return create_async_engine(
        settings.sqlalchemy_database_url,
        echo=settings.database_echo,
        pool_pre_ping=True,
        # Управляемые PostgreSQL закрывают простаивающие соединения.
        pool_recycle=1800,
        hide_parameters=True,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
    )


settings = get_settings()
engine = create_engine(settings)
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Выдаёт сессию на один HTTP-запрос и гарантированно закрывает её."""
    async with async_session_factory() as session:
        yield session
