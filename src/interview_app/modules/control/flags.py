"""Реестр функций с выключателями; защиты безопасности сюда не входят.

Проверка подписи initData, права, лимиты запросов и заголовки безопасности
не являются флагами и не могут быть выключены из интерфейса.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from interview_app.modules.control.access import Principal
from interview_app.modules.control.models import Flag, UserAccess


@dataclass(frozen=True)
class Spec:
    """Описание функции."""

    key: str
    title: str
    description: str
    default: bool = True


REGISTRY = {
    s.key: s
    for s in (
        Spec(
            "report_button",
            "Кнопка «Сообщить об ошибке»",
            "Ссылка на форму обратной связи в уроке и в разборе ответа.",
        ),
        Spec(
            "exam_mode",
            "Режим экзамена",
            "Запуск новых экзаменов. Начатые экзамены можно завершить всегда.",
        ),
    )
}
AUDIENCES = ("everyone", "owner", "admins", "beta", "selected")


async def evaluate(db: AsyncSession, principal: Principal) -> dict[str, bool]:
    """Итоговые значения флагов для пользователя (решает только сервер)."""
    rows = {f.key: f for f in await db.scalars(select(Flag))}
    beta: bool | None = None
    result: dict[str, bool] = {}
    for key, spec in REGISTRY.items():
        flag = rows.get(key)
        if flag is None:
            result[key] = spec.default
            continue
        if not flag.enabled:
            result[key] = False
            continue
        match flag.audience:
            case "everyone":
                on = True
            case "owner":
                on = principal.role == "owner"
            case "admins":
                on = principal.role != "user"
            case "beta":
                if beta is None:
                    access = await db.get(UserAccess, principal.user.id)
                    beta = bool(access and access.beta)
                on = beta or principal.role == "owner"
            case _:
                on = principal.telegram_id in (flag.users or [])
        result[key] = on
    return result


async def enabled(db: AsyncSession, principal: Principal, key: str) -> bool:
    """Значение одного флага."""
    return (await evaluate(db, principal))[key]
