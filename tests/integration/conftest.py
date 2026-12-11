"""Общая миграция выделенной тестовой PostgreSQL."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from analytics_fixtures import case as case
from control_fixtures import stand as stand
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def get_test_database_url() -> str:
    """Возвращает URL только безопасной выделенной тестовой базы."""
    value = os.getenv("TEST_DATABASE_URL")
    if not value:
        pytest.skip("TEST_DATABASE_URL не задан")
    database = make_url(value).database or ""
    if database != "interview_app_test":
        pytest.fail("Требуется выделенная база interview_app_test")
    return value


async def reset_test_schema(database_url: str) -> None:
    """Пересоздаёт public schema только после проверки имени test-базы."""
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DROP SCHEMA public CASCADE"))
            await connection.execute(text("CREATE SCHEMA public"))
    finally:
        await engine.dispose()


def apply_migrations(database_url: str) -> None:
    """Применяет настоящие Alembic-миграции в отдельном процессе."""
    alembic = Path(sys.executable).with_name("alembic")
    if not alembic.exists():
        pytest.fail("Команда alembic не найдена в виртуальном окружении")
    environment = os.environ.copy()
    environment["APP_DATABASE_URL"] = database_url
    subprocess.run(
        [str(alembic), "upgrade", "head"],
        cwd=PROJECT_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    """Создаёт чистую схему и проверяет миграцию перед тестами."""
    database_url = get_test_database_url()
    asyncio.run(reset_test_schema(database_url))
    apply_migrations(database_url)
    return database_url
