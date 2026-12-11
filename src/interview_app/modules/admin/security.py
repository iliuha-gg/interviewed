"""Проверка паролей сотрудников, ограничения входа и управление доступом."""

import argparse
import asyncio
import getpass
import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from interview_app.db.session import async_session_factory
from interview_app.modules.admin.models import Audit, BrowserSession, Staff

ACCESS = {
    "owner": {"content", "users", "staff", "audit"},
    "editor": {"content", "audit"},
    "support": {"users"},
}
COOKIE = "interview_admin"
NONCE = "interview_admin_login"
COST = asyncio.Semaphore(2)


def digest(value: str) -> str:
    """Возвращает отпечаток токена."""
    return hashlib.sha256(value.encode()).hexdigest()


def csrf(token: str) -> str:
    """Привязывает проверочное значение формы к текущей сессии."""
    return hmac.new(token.encode(), b"admin-form-v1", "sha256").hexdigest()


def password_hash(password: str, salt: str | None = None) -> str:
    """Вычисляет scrypt с индивидуальной солью."""
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=32768,
        r=8,
        p=1,
        maxmem=64 * 1024 * 1024,
    )
    return salt + "." + key.hex()


def audit(db: AsyncSession, actor: str, action: str, entity: str, summary: str) -> None:
    """Добавляет событие в транзакцию изменения."""
    db.add(
        Audit(
            at=datetime.now(UTC),
            actor=actor,
            action=action,
            entity=entity,
            summary=summary,
        )
    )


async def limit(db: AsyncSession, key: str, maximum: int) -> bool:
    """Атомарно резервирует попытку в десятиминутном окне PostgreSQL."""
    row = await db.scalar(
        text("""
        INSERT INTO admin_login_limits(key,until,hits)
          VALUES (:key,now()+interval '10 minutes',1)
        ON CONFLICT(key) DO UPDATE SET
          hits=CASE WHEN admin_login_limits.until<=now() THEN 1
            ELSE admin_login_limits.hits+1 END,
          until=CASE WHEN admin_login_limits.until<=now() THEN excluded.until
            ELSE admin_login_limits.until END
        RETURNING hits
    """),
        {"key": digest(key)},
    )
    return row <= maximum


async def login(
    db: AsyncSession, name: str, password: str, ip: str
) -> tuple[str | None, int]:
    """Ограничивает вычисления хеша и выдаёт сессию только активному сотруднику."""
    await db.execute(text("DELETE FROM admin_login_limits WHERE until<=now()"))
    staff = await db.get(Staff, name)
    allowed = await limit(db, "ip/" + ip, 24)
    if staff:
        allowed = await limit(db, "staff/" + name, 8) and allowed
    await db.commit()
    if not allowed:
        return None, 429
    salt = staff.password_hash.split(".")[0] if staff else "0" * 32
    async with COST:
        result = await run_in_threadpool(password_hash, password, salt)
    if (
        not staff
        or not staff.active
        or not hmac.compare_digest(result, staff.password_hash)
    ):
        return None, 401
    # Блокировка сериализует выдачу сессии с одновременным отзывом доступа.
    current = await db.scalar(
        select(Staff.password_hash)
        .where(Staff.login == name, Staff.active)
        .with_for_update()
    )
    if not current or not hmac.compare_digest(result, current):
        return None, 401
    token = secrets.token_urlsafe(32)
    await db.execute(
        delete(BrowserSession).where(BrowserSession.expires_at <= func.now())
    )
    db.add(
        BrowserSession(
            digest=digest(token),
            login=name,
            expires_at=datetime.now(UTC) + timedelta(hours=8),
        )
    )
    audit(db, name, "login", "admin", "Вход в панель")
    await db.commit()
    return token, 200


async def create_staff(db: AsyncSession, name: str, password: str, role: str) -> None:
    """Создаёт независимую учётную запись после проверки реквизитов."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,63}", name) or role not in ACCESS:
        raise ValueError("Логин должен содержать 2–64 латинских символа")
    if not 14 <= len(password) <= 256:
        raise ValueError("Используйте пароль длиной 14–256 символов")
    if await db.get(Staff, name):
        raise ValueError("Такой логин уже занят")
    db.add(
        Staff(login=name, role=role, password_hash=password_hash(password), active=True)
    )
    audit(db, "CLI", "create_staff", name, role)
    await db.commit()


async def set_staff_active(
    db: AsyncSession, actor: str, name: str, active: bool
) -> None:
    """Сериализует блокировку сотрудников и сохраняет доступ владельца."""
    await db.execute(text("SELECT pg_advisory_xact_lock(606002)"))
    staff = await db.get(Staff, name, with_for_update=True, populate_existing=True)
    if not staff:
        raise ValueError("Сотрудник не найден")
    if staff.active and not active and staff.role == "owner":
        owners = await db.scalar(
            select(func.count())
            .select_from(Staff)
            .where(Staff.role == "owner", Staff.active)
        )
        if owners <= 1:
            raise ValueError("Нельзя заблокировать последнего активного владельца")
    staff.active = active
    if not active:
        await db.execute(delete(BrowserSession).where(BrowserSession.login == name))
    audit(db, actor, "staff_status", name, "Активен" if active else "Заблокирован")


def main() -> None:
    """Создаёт сотрудника через скрытый ввод пароля в терминале."""
    parser = argparse.ArgumentParser(description="Создание сотрудника панели")
    parser.add_argument("login")
    parser.add_argument("--role", choices=ACCESS, default="owner")
    args = parser.parse_args()
    password = getpass.getpass("Пароль (минимум 14 символов): ")
    if password != getpass.getpass("Повторите пароль: "):
        parser.exit(1, "Пароли различаются\n")

    async def run() -> None:
        async with async_session_factory() as db:
            await create_staff(db, args.login, password, args.role)

    try:
        asyncio.run(run())
    except ValueError as exc:
        parser.exit(1, str(exc) + "\n")
    print("Учётная запись создана")


if __name__ == "__main__":
    main()
