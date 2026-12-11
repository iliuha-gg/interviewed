"""Запускает изолированный визуальный стенд с временным кластером PostgreSQL."""

import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


async def serve() -> None:
    """Импортирует опубликованный курс и запускает API для локального Vite.

    Клиент проходит обычную авторизацию: в разработке Vite выполняет
    ``/auth/dev/login`` (аккаунт 801 содержит подготовленную историю).
    """
    import uvicorn
    from httpx import AsyncClient
    from sqlalchemy import select
    from starlette.responses import PlainTextResponse
    from starlette.types import Receive, Scope, Send

    from interview_app.api.routes.identity import limit_login
    from interview_app.db.session import async_session_factory
    from interview_app.main import create_app
    from interview_app.modules.catalog.importer import import_content
    from interview_app.modules.identity.models import User
    from interview_app.modules.identity.service import issue
    from interview_app.modules.identity.telegram import TelegramUser
    from interview_app.modules.learning.schemas import ReadingUpdate
    from interview_app.modules.learning.service import save

    sys.path.insert(0, str(ROOT / "tests/integration"))
    from analytics_fixtures import attempt, pool

    async with async_session_factory() as db, AsyncClient() as client:
        await import_content(db, ROOT / "source_materials/source_materials")
        await issue(
            db,
            TelegramUser(id=801, first_name="Анна", last_name="Котова"),
            86400,
            local=True,
        )
        uid = (await db.scalars(select(User.id))).one()
        questions = await pool(db)
        for index, days in enumerate([22, 12, 7, 5, 3, 2, 1, 0]):
            subset = questions[index : index + 10]
            await attempt(
                (client, db, uid),
                subset,
                5 + index % 5,
                when=datetime.now(UTC) - timedelta(days=days, minutes=20),
            )
        await attempt(
            (client, db, uid), questions[-10:], 2, answered=3, status="active"
        )
        for lesson in ["py-types", "py-collections", "py-dict"]:
            await save(
                db,
                uid,
                lesson,
                ReadingUpdate(revision=0, completed=lesson != "py-dict"),
            )
        # Делегированный администратор стенда: модератор, ещё не входил.
        from interview_app.modules.control.models import AdminAssignment, AdminGrant
        from interview_app.modules.control.permissions import PRESETS

        db.add(
            AdminAssignment(telegram_id=7000000002, status="active", preset="Moderator")
        )
        await db.flush()
        db.add_all(
            AdminGrant(telegram_id=7000000002, permission=p)
            for p in sorted(PRESETS["moderator"][1])
        )
        await db.commit()
    api = create_app()
    # Одноразовый стенд: e2e-прогоны в двух браузерах входят чаще 30 раз в минуту.
    api.dependency_overrides[limit_login] = lambda: None

    async def preview(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            hosts = {b"127.0.0.1:8178", b"127.0.0.1:5173", b"localhost:5173"}
            origins = {b"http://127.0.0.1:5173", b"http://localhost:5173"}
            if (
                not scope["path"].startswith("/api/v1/")
                or headers.get(b"host") not in hosts
                or headers.get(b"origin") not in origins | {None}
                or headers.get(b"sec-fetch-site") == b"cross-site"
            ):
                await PlainTextResponse("Доступ закрыт", 403)(scope, receive, send)
                return
            if scope["path"] == "/api/v1/visual-fixture":
                await PlainTextResponse(
                    "interview-stage8-isolated", headers={"Cache-Control": "no-store"}
                )(scope, receive, send)
                return
        await api(scope, receive, send)

    await uvicorn.Server(
        uvicorn.Config(preview, host="127.0.0.1", port=8178, access_log=False)
    ).serve()


def main() -> None:
    """Создаёт одноразовые данные в закрытом каталоге Unix-сокета."""
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "src"))
    with TemporaryDirectory(prefix="interview-ui-", dir="/tmp") as temp:
        data = str(Path(temp) / "data")
        subprocess.run(
            [
                "initdb",
                "-D",
                data,
                "-U",
                "stage8",
                "--auth-local=trust",
                "--auth-host=reject",
                "--no-locale",
                "--encoding=UTF8",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                "pg_ctl",
                "-D",
                data,
                "-l",
                f"{temp}/postgres.log",
                "-o",
                f"-k {temp} -c listen_addresses='' -p 5488",
                "-w",
                "start",
            ],
            check=True,
        )
        try:
            os.environ.update(
                APP_DATABASE_URL=f"postgresql+asyncpg://stage8@localhost:5488/postgres?host={temp}",
                APP_ENV="test",
                APP_DEV_AUTH="true",
                # Только для одноразового стенда: e2e подписывает initData этим
                # токеном и входит как владелец (7000000001) или администратор.
                APP_BOT_TOKEN="424242:preview-stand-token",
                APP_OWNER_TELEGRAM_ID="7000000001",
                APP_DATABASE_ECHO="false",
                PYTHONPATH=str(ROOT / "src"),
            )
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"], check=True
            )
            asyncio.run(serve())
        finally:
            subprocess.run(
                ["pg_ctl", "-D", data, "-m", "fast", "-w", "stop"], check=True
            )


if __name__ == "__main__":
    main()
