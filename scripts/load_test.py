"""Локальная нагрузка смешанным сценарием на изолированный стенд.

Только для локального сервера на тестовой базе: адрес обязан быть 127.0.0.1.
Каждый виртуальный пользователь входит через подписанный initData, затем в
замкнутом цикле без пауз читает каталог и уроки, проходит тренировку или
экзамен и смотрит статистику и ошибки. Печатает JSON с RPS и задержками.

    python scripts/load_test.py --users 50 --seconds 30 --token <тестовый токен>
"""

import argparse
import asyncio
import hmac
import json
import random
import time
from collections import defaultdict
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httpx


def init_data(user_id: int, token: str) -> str:
    """Подписывает initData так же, как клиент Telegram."""
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "load",
        "user": json.dumps({"id": user_id, "first_name": "Нагрузка"}),
    }
    key = hmac.digest(b"WebAppData", token.encode(), "sha256")
    lines = "\n".join(f"{k}={v}" for k, v in sorted(fields.items())).encode()
    return urlencode({**fields, "hash": hmac.digest(key, lines, "sha256").hex()})


class Recorder:
    """Задержки по группам запросов и ошибки."""

    def __init__(self) -> None:
        """Пустые счётчики."""
        self.times: dict[str, list[float]] = defaultdict(list)
        self.errors: dict[str, int] = defaultdict(int)

    async def call(
        self, http: httpx.AsyncClient, group: str, method: str, url: str, **kw
    ):
        """Выполняет запрос и записывает задержку или ошибку."""
        start = time.perf_counter()
        try:
            reply = await http.request(method, url, **kw)
        except httpx.HTTPError as error:
            self.errors[f"{group}:{type(error).__name__}"] += 1
            return None
        self.times[group].append(time.perf_counter() - start)
        if reply.status_code >= 400:
            self.errors[f"{group}:{reply.status_code}"] += 1
            return None
        return reply.json() if reply.content else {}


async def user(n: int, args, rec: Recorder, stop: float, catalog: dict) -> None:
    """Один виртуальный пользователь: вход и цикл сценария."""
    async with httpx.AsyncClient(base_url=args.url + "/api/v1", timeout=30) as http:
        token = await rec.call(
            http,
            "auth",
            "POST",
            "/auth/telegram",
            json={"initData": init_data(args.base_id + n, args.token)},
        )
        if not token:
            return
        http.headers["Authorization"] = "Bearer " + token["access_token"]
        loop = 0
        while time.monotonic() < stop:
            loop += 1
            subject = random.choice(catalog["subjects"])
            await rec.call(http, "dashboard", "GET", "/dashboard")
            await rec.call(http, "catalog", "GET", "/catalog/subjects")
            await rec.call(http, "theory", "GET", f"/catalog/subjects/{subject}/theory")
            await rec.call(
                http,
                "lesson",
                "GET",
                "/catalog/lessons/" + random.choice(catalog["lessons"]),
            )
            mode = "exam" if loop % 3 == 0 else "practice"
            attempt = await rec.call(
                http,
                "start",
                "POST",
                "/quiz/attempts",
                json={
                    "request_key": str(uuid4()),
                    "mode": mode,
                    "count": 5,
                    "subject_id": subject,
                },
            )
            if attempt:
                path = f"/quiz/attempts/{attempt['id']}"
                revision = attempt.get("revision", 0)
                for position in range(1, attempt["total"] + 1):
                    q = await rec.call(
                        http, "question", "GET", f"{path}/questions/{position}"
                    )
                    if not q:
                        break
                    answered = await rec.call(
                        http,
                        "answer",
                        "PUT",
                        f"{path}/questions/{position}/answer",
                        json={
                            "revision": revision,
                            "question_id": q["question_id"],
                            "option_id": random.choice(q["options"])["id"],
                        },
                    )
                    if not answered:
                        break
                    revision = answered.get("revision", revision + 1)
                await rec.call(
                    http,
                    "complete",
                    "POST",
                    path + "/complete",
                    json={"revision": revision},
                )
            await rec.call(http, "stats", "GET", "/statistics/overview")
            await rec.call(http, "mistakes", "GET", "/mistakes")


def pct(values: list[float], p: float) -> float:
    """Перцентиль в миллисекундах."""
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(len(ordered) * p))] * 1000, 1)


async def main() -> None:
    """Запускает пользователей и печатает сводку."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8300")
    parser.add_argument("--users", type=int, default=10)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--token", required=True)
    parser.add_argument("--base-id", type=int, default=7_000_000_000)
    args = parser.parse_args()
    if urlsplit(args.url).hostname not in {"127.0.0.1", "localhost"}:
        raise SystemExit("Нагрузка разрешена только на локальный стенд")
    async with httpx.AsyncClient(base_url=args.url + "/api/v1") as http:
        subjects = [s["id"] for s in (await http.get("/catalog/subjects")).json()]
        theory = (await http.get(f"/catalog/subjects/{subjects[0]}/theory")).json()
    lessons = [lesson["id"] for ch in theory["chapters"] for lesson in ch["lessons"]]
    catalog = {"subjects": subjects, "lessons": lessons}
    rec = Recorder()
    started = time.monotonic()
    stop = started + args.seconds
    await asyncio.gather(
        *(user(n, args, rec, stop, catalog) for n in range(args.users))
    )
    elapsed = time.monotonic() - started
    total = sum(len(v) for v in rec.times.values())
    errors = sum(rec.errors.values())
    every = [t for v in rec.times.values() for t in v]
    print(
        json.dumps(
            {
                "users": args.users,
                "seconds": round(elapsed, 1),
                "requests": total + errors,
                "rps": round(total / elapsed, 1),
                "p50_ms": pct(every, 0.5),
                "p95_ms": pct(every, 0.95),
                "p99_ms": pct(every, 0.99),
                "error_rate": round(errors / max(1, total + errors) * 100, 2),
                "errors": dict(rec.errors),
                "groups": {
                    k: {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95)}
                    for k, v in rec.times.items()
                },
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
