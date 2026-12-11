"""Рассылки: очередь доставки в PostgreSQL и отправитель с учётом retry_after.

Каждая доставка — строка ``control_deliveries`` с уникальной парой
(рассылка, получатель), поэтому повторная постановка не отправит дважды.
Отправитель забирает пачку через ``FOR UPDATE SKIP LOCKED`` и ставит аренду:
если процесс упал посреди пачки, строки вернутся в работу после ``LEASE``.
Транспорт подменяется в тестах; настоящий вызывается только при
``APP_BROADCAST_WORKER=true``.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from interview_app.core.config import get_settings

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 5
BURST = 30.0  # секунд частого опроса после сигнала или отправленной пачки
_wake: asyncio.Event | None = None


def wake() -> None:
    """Будит отправителя этого процесса: появились новые доставки."""
    if _wake is not None:
        _wake.set()


AUDIENCES = ("all", "approved", "beta", "active", "inactive", "selected")


@dataclass(frozen=True)
class Outcome:
    """Результат одной отправки."""

    status: str  # sent | blocked | retry | failed
    retry_after: int = 0
    error: str | None = None


class Transport(Protocol):
    """Способ доставки сообщения пользователю."""

    async def send(self, chat_id: int, text: str) -> Outcome:
        """Отправляет текст; не бросает исключений."""
        ...


class TelegramTransport:
    """Bot API sendMessage; токен не попадает в журнал и ошибки."""

    def __init__(self, token: str) -> None:
        """Сохраняет токен в памяти процесса."""
        self.url = f"https://api.telegram.org/bot{token}/sendMessage"

    async def send(self, chat_id: int, text: str) -> Outcome:
        """Разбирает ответы 429 (retry_after), 403 (бот заблокирован) и сбои."""
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                res = await client.post(
                    self.url,
                    json={
                        "chat_id": chat_id,
                        "text": text,
                        "link_preview_options": {"is_disabled": True},
                    },
                )
            body = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            return Outcome("retry", 5, type(exc).__name__)
        if body.get("ok"):
            return Outcome("sent")
        retry = (body.get("parameters") or {}).get("retry_after")
        if res.status_code == 429 and isinstance(retry, int):
            return Outcome("retry", min(max(retry, 1), 3600), "429")
        if res.status_code == 403:
            return Outcome("blocked", error="403")
        if res.status_code >= 500:
            return Outcome("retry", 10, str(res.status_code))
        return Outcome("failed", error=str(body.get("description", ""))[:200])


def default_transport() -> Transport | None:
    """Настоящий транспорт, если задан токен бота."""
    token = get_settings().bot_token
    return TelegramTransport(token.get_secret_value()) if token else None


AUDIENCE_SQL = """
SELECT u.telegram_id FROM users u
LEFT JOIN control_user_access a ON a.user_id = u.id
WHERE u.telegram_id > 0 AND u.is_active AND NOT coalesce(a.blocked, false)
  AND CASE :audience
    WHEN 'all' THEN true
    WHEN 'approved' THEN a.state = 'approved'
      AND (a.expires_at IS NULL OR a.expires_at > now())
    WHEN 'beta' THEN coalesce(a.beta, false)
    WHEN 'active' THEN EXISTS (
      SELECT 1 FROM quiz_attempts q WHERE q.user_id = u.id
        AND q.started_at > now() - interval '7 days')
      OR EXISTS (SELECT 1 FROM lesson_progress p WHERE p.user_id = u.id
        AND p.last_opened_at > now() - interval '7 days')
    WHEN 'inactive' THEN NOT EXISTS (
      SELECT 1 FROM quiz_attempts q WHERE q.user_id = u.id
        AND q.started_at > now() - interval '30 days')
      AND NOT EXISTS (SELECT 1 FROM lesson_progress p WHERE p.user_id = u.id
        AND p.last_opened_at > now() - interval '30 days')
    WHEN 'selected' THEN u.telegram_id = ANY(:selected)
  END
"""


async def count(db: AsyncSession, audience: str, selected: list[int]) -> int:
    """Число получателей сейчас."""
    return await db.scalar(
        text(f"SELECT count(*) FROM ({AUDIENCE_SQL}) r"),
        {"audience": audience, "selected": selected},
    )


async def enqueue(db: AsyncSession, broadcast_id: int) -> int:
    """Ставит доставки в очередь; вызывается в транзакции запуска."""
    row = (
        await db.execute(
            text("SELECT audience, selected FROM control_broadcasts WHERE id = :id"),
            {"id": broadcast_id},
        )
    ).one()
    result = await db.execute(
        text(
            f"""INSERT INTO control_deliveries (broadcast_id, telegram_id)
            SELECT :id, r.telegram_id FROM ({AUDIENCE_SQL}) r
            ON CONFLICT DO NOTHING"""
        ),
        {"id": broadcast_id, "audience": row.audience, "selected": row.selected},
    )
    return result.rowcount


CLAIM = text("""
UPDATE control_deliveries d SET status = 'sending', attempts = attempts + 1,
  next_at = now() + :lease
FROM control_broadcasts b
WHERE b.id = d.broadcast_id AND b.status = 'sending'
  AND (d.broadcast_id, d.telegram_id) IN (
    SELECT x.broadcast_id, x.telegram_id FROM control_deliveries x
    JOIN control_broadcasts y ON y.id = x.broadcast_id AND y.status = 'sending'
    WHERE x.status IN ('pending', 'sending') AND x.next_at <= now()
    ORDER BY x.next_at LIMIT :limit FOR UPDATE OF x SKIP LOCKED)
RETURNING d.broadcast_id, d.telegram_id, d.attempts, b.text
""")
FINISH = text("""
UPDATE control_broadcasts b SET
  sent = (SELECT count(*) FROM control_deliveries d
          WHERE d.broadcast_id = b.id AND d.status = 'sent'),
  failed = (SELECT count(*) FROM control_deliveries d
            WHERE d.broadcast_id = b.id AND d.status IN ('failed', 'blocked')),
  status = CASE WHEN EXISTS (SELECT 1 FROM control_deliveries d
      WHERE d.broadcast_id = b.id AND d.status IN ('pending', 'sending'))
    THEN b.status ELSE 'done' END,
  finished_at = CASE WHEN EXISTS (SELECT 1 FROM control_deliveries d
      WHERE d.broadcast_id = b.id AND d.status IN ('pending', 'sending'))
    THEN NULL ELSE now() END
WHERE b.status = 'sending'
""")


async def process(
    factory: async_sessionmaker[AsyncSession],
    transport: Transport,
    limit: int = 25,
    pause: float = 0.0,
) -> int:
    """Одна пачка доставок; возвращает число обработанных строк."""
    async with factory() as db:
        claimed = (await db.execute(CLAIM, {"lease": LEASE, "limit": limit})).all()
        await db.commit()
    for row in claimed:
        outcome = await transport.send(row.telegram_id, row.text)
        if outcome.status == "retry" and row.attempts < MAX_ATTEMPTS:
            status, delay = "pending", timedelta(seconds=outcome.retry_after)
        else:
            status = "failed" if outcome.status == "retry" else outcome.status
            delay = timedelta(0)
        async with factory() as db:
            # Отменённая рассылка не перезаписывается результатом доставки.
            await db.execute(
                text("""UPDATE control_deliveries SET status = :status,
                  next_at = now() + :delay, error = :error
                  WHERE broadcast_id = :b AND telegram_id = :t
                    AND status = 'sending'"""),
                {
                    "status": status,
                    "delay": delay,
                    "error": outcome.error,
                    "b": row.broadcast_id,
                    "t": row.telegram_id,
                },
            )
            await db.commit()
        if outcome.status == "retry" and outcome.retry_after and pause:
            # Лимит Bot API: остаток пачки ждёт, а не получает 429 повторно.
            await asyncio.sleep(min(outcome.retry_after, 30))
        elif pause:
            await asyncio.sleep(pause)
    async with factory() as db:
        await db.execute(FINISH)
        await db.commit()
    return len(claimed)


NEXT_DUE = text("""
SELECT EXTRACT(EPOCH FROM min(d.next_at) - now()) FROM control_deliveries d
JOIN control_broadcasts b ON b.id = d.broadcast_id AND b.status = 'sending'
WHERE d.status IN ('pending', 'sending')
""")


async def next_due(factory: async_sessionmaker[AsyncSession]) -> float | None:
    """Секунды до ближайшей доставки (повтор или истёкшая аренда); None — пусто."""
    async with factory() as db:
        value = await db.scalar(NEXT_DUE)
    return None if value is None else float(value)


async def run(
    factory: async_sessionmaker[AsyncSession],
    transport_factory: Callable[[], Transport | None] = default_transport,
) -> None:
    """Фоновый цикл отправителя в процессе API (включается настройкой).

    В простое не опрашивает базу постоянно, чтобы засыпающий PostgreSQL
    (Neon Free) мог остановиться: ждёт сигнала wake(), срока ближайшего
    повтора или контрольного опроса раз в APP_BROADCAST_IDLE_SECONDS.
    """
    global _wake
    transport = transport_factory()
    if transport is None:
        log.warning("broadcast worker: bot token is not configured")
        return
    settings = get_settings()
    pause = 1 / settings.broadcast_rate
    idle = float(settings.broadcast_idle_seconds)
    loop = asyncio.get_running_loop()
    signal = _wake = asyncio.Event()
    busy_until = loop.time() + BURST  # после старта процесса — проверить очередь
    while True:
        try:
            done = await process(factory, transport, pause=pause)
            if done:
                busy_until = loop.time() + BURST
                continue
            if loop.time() < busy_until:
                await asyncio.sleep(min(2.0, busy_until - loop.time()))
                continue
            due = await next_due(factory)
            timeout = idle if due is None else min(max(due, 2.0), idle)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — цикл не должен умирать
            log.error("broadcast worker failed: %s", type(exc).__name__)
            await asyncio.sleep(2)
            continue
        try:
            await asyncio.wait_for(signal.wait(), timeout)
        except TimeoutError:
            pass
        if signal.is_set():
            signal.clear()
            busy_until = loop.time() + BURST
