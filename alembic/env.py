"""Асинхронное окружение миграций Alembic."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from interview_app.core.config import get_settings
from interview_app.db.base import Base
from interview_app.modules.admin import models as admin_models  # noqa: F401
from interview_app.modules.analytics.models import LessonCompletion  # noqa: F401
from interview_app.modules.catalog import models  # noqa: F401
from interview_app.modules.control import models as control_models  # noqa: F401
from interview_app.modules.identity.models import User, UserSession  # noqa: F401
from interview_app.modules.learning.models import LessonProgress  # noqa: F401
from interview_app.modules.quiz.models import Attempt, AttemptItem  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.sqlalchemy_database_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Генерирует SQL без подключения к базе."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: object) -> None:
    """Выполняет миграции через синхронный адаптер подключения."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Создаёт асинхронный движок и применяет миграции."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
