"""Удаляет записи журнала Mini App старше заданного срока (политика хранения).

Запуск вручную или по cron: ``python scripts/audit_retention.py --days 365``.
По умолчанию только показывает, сколько записей будет удалено; ``--apply``
удаляет. Журнал панели этапа 6 (admin_audit) не затрагивается.
"""

import argparse
import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from interview_app.core.config import get_settings


async def main(days: int, apply: bool) -> None:
    """Подсчёт и удаление в одной транзакции."""
    engine = create_async_engine(get_settings().sqlalchemy_database_url)
    try:
        async with engine.begin() as conn:
            params = {"days": days}
            where = "at < now() - make_interval(days => :days)"
            total = await conn.scalar(
                text(f"SELECT count(*) FROM control_audit WHERE {where}"), params
            )
            print(f"Старше {days} дн.: {total}")
            if apply and total:
                await conn.execute(text("SET LOCAL interview.audit_retention = 'on'"))
                await conn.execute(
                    text(f"DELETE FROM control_audit WHERE {where}"), params
                )
                print("Удалено.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.days < 30:
        parser.error("Минимальный срок хранения — 30 дней")
    asyncio.run(main(args.days, args.apply))
