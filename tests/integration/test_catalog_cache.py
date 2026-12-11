"""Инвалидация опубликованного контента между транзакциями и процессами."""

import asyncio
import json
import os
import shutil
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from analytics_fixtures import ROOT
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from interview_app.db.session import get_session
from interview_app.main import create_app
from interview_app.modules.catalog.importer import import_content


@pytest.mark.integration
async def test_conditional_catalog_after_external_import(
    migrated_database_url: str, tmp_path: Path
) -> None:
    app = create_app()
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine)

    async def session() -> AsyncIterator[AsyncSession]:
        async with factory() as db:
            yield db

    count = 0

    def counted(*args: object) -> None:
        nonlocal count
        count += 1

    app.dependency_overrides[get_session] = session
    try:
        async with factory.begin() as db:
            await import_content(db, ROOT)
        event.listen(engine.sync_engine, "before_cursor_execute", counted)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test/api/v1/"
        ) as client:
            url = "catalog/lessons/py-types"
            original = await client.get(url)
            assert original.status_code == 200
            assert original.headers["content-encoding"] == "gzip"
            assert int(original.headers["content-length"]) < len(original.content)
            e = original.headers["etag"]
            before = count
            conditional = await client.get(
                url, headers={"If-None-Match": '"other", ' + e[2:]}
            )
            assert conditional.status_code == 304 and not conditional.content
            assert count - before == 1
            plain = await client.get(
                url, headers={"Accept-Encoding": "gzip;q=0, *;q=1"}
            )
            assert (
                plain.content == original.content
                and "content-encoding" not in plain.headers
            )
            contents = await client.get("catalog/chapters/chapter-01/lessons")
            assert len(contents.json()) == 7 and "concepts" not in contents.text
            for directory in ("theory", "tests"):
                shutil.copytree(ROOT / directory, tmp_path / directory)
            for name in ("course.json", "questions.json"):
                shutil.copyfile(ROOT / name, tmp_path / name)
            file = tmp_path / "theory/python.json"
            data = json.loads(file.read_text())
            lesson = next(
                row
                for ch in data["chapters"]
                for row in ch.get("lessons", [])
                if row["id"] == "py-types"
            )
            lesson["version"] += 1
            lesson["title"] = "Обновление в другом процессе"
            file.write_text(json.dumps(data))
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "interview_app.modules.catalog.importer",
                "--content-root",
                str(tmp_path),
                env={
                    **os.environ,
                    "APP_DATABASE_URL": migrated_database_url,
                    "PYTHONPATH": str(ROOT.parents[1] / "src"),
                },
            )
            assert await proc.wait() == 0
            changed = await client.get(url, headers={"If-None-Match": e})
            assert (
                changed.status_code == 200
                and changed.json()["title"] == lesson["title"]
            )
            assert changed.headers["etag"] != e
            async with factory.begin() as db:
                await db.execute(
                    text("UPDATE chapters SET status='planned' WHERE id='chapter-01'")
                )
            hidden = await client.get(
                url, headers={"If-None-Match": changed.headers["etag"]}
            )
            assert (
                hidden.status_code == 404
                and "no-store" in hidden.headers["cache-control"]
            )
            assert (
                await client.get("catalog/chapters/chapter-01/lessons")
            ).status_code == 404
    finally:
        async with factory.begin() as db:
            await import_content(db, ROOT)
        await engine.dispose()
