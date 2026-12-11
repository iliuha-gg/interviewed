"""Измеряет публичные GET в процессе ASGI на настроенной PostgreSQL."""

import asyncio
import logging
from statistics import median
from time import perf_counter

from httpx import ASGITransport, AsyncClient
from sqlalchemy import event

from interview_app.core.config import get_settings
from interview_app.db.session import engine
from interview_app.main import app


async def main() -> None:
    """Выводит сетевые байты, число SQL и медиану десяти прогретых запросов."""
    count = 0

    def counted(*args: object) -> None:
        nonlocal count
        count += 1

    logging.getLogger("httpx").setLevel(logging.WARNING)
    event.listen(engine.sync_engine, "before_cursor_execute", counted)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://benchmark"
        ) as client:
            for path in (
                "subjects",
                "subjects/python/theory",
                "subjects/django/theory",
                "lessons/py-types",
            ):
                url = get_settings().api_prefix + "/catalog/" + path
                warm = await client.get(url)
                if warm.status_code == 404:
                    continue
                warm.raise_for_status()
                for encoding, validate in [
                    ("identity", False),
                    ("gzip", False),
                    ("gzip", True),
                ]:
                    headers = {"Accept-Encoding": encoding}
                    if validate:
                        if "etag" not in warm.headers:
                            continue
                        headers["If-None-Match"] = warm.headers["etag"]
                    durations = []
                    start = count
                    for _ in range(10):
                        tick = perf_counter()
                        async with client.stream("GET", url, headers=headers) as r:
                            body = b"".join([chunk async for chunk in r.aiter_raw()])
                        durations.append((perf_counter() - tick) * 1000)
                    print(
                        path,
                        encoding,
                        r.status_code,
                        len(body),
                        (count - start) / 10,
                        round(median(durations), 2),
                    )
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", counted)
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
