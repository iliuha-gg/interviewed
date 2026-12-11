"""Типизированный реестр делегируемых прав и встроенных наборов.

Права владельца (назначение администраторов, их права, наборы, глобальная
политика доступа, удержание аудита) в реестр не входят и не назначаются.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Permission:
    """Одно делегируемое право."""

    key: str
    group: str
    title: str
    description: str
    requires: tuple[str, ...] = ()
    sensitive: bool = False


GROUPS: dict[str, str] = {
    "users": "Пользователи",
    "content": "Content Studio",
    "analytics": "Аналитика",
    "feedback": "Обратная связь",
    "invitations": "Приглашения",
    "broadcasts": "Рассылки",
    "features": "Функции",
    "system": "Система",
}

_P = Permission
_ITEMS = (
    _P("users.read", "users", "Просмотр пользователей", "Список, профиль, прогресс"),
    _P(
        "users.access.grant",
        "users",
        "Выдача доступа",
        "Одобрение заявок, бета-доступ, срок доступа",
        ("users.read",),
    ),
    _P(
        "users.access.revoke",
        "users",
        "Отзыв доступа",
        "Отзыв доступа и бета-доступа",
        ("users.read",),
    ),
    _P(
        "users.block",
        "users",
        "Блокировка",
        "Блокирует вход в приложение",
        ("users.read",),
        True,
    ),
    _P(
        "users.unblock", "users", "Разблокировка", "Снимает блокировку", ("users.read",)
    ),
    _P(
        "users.notes.read",
        "users",
        "Чтение заметок",
        "Служебные заметки о пользователе",
        ("users.read",),
    ),
    _P(
        "users.notes.write",
        "users",
        "Запись заметок",
        "Добавление служебных заметок",
        ("users.notes.read",),
    ),
    _P(
        "users.export",
        "users",
        "Экспорт пользователей",
        "CSV без токенов и сессий",
        ("users.read",),
        True,
    ),
    _P("content.read", "content", "Просмотр контента", "Каталог, карточки, черновики"),
    _P(
        "content.questions.create", "content", "Создание заданий", "", ("content.read",)
    ),
    _P(
        "content.questions.edit",
        "content",
        "Правка заданий",
        "Черновики заданий",
        ("content.read",),
    ),
    _P("content.lessons.create", "content", "Создание уроков", "", ("content.read",)),
    _P(
        "content.lessons.edit",
        "content",
        "Правка уроков",
        "Черновики уроков",
        ("content.read",),
    ),
    _P(
        "content.concepts.create",
        "content",
        "Создание концептов",
        "",
        ("content.lessons.edit",),
    ),
    _P(
        "content.concepts.edit",
        "content",
        "Правка концептов",
        "Концепты внутри урока",
        ("content.lessons.edit",),
    ),
    _P(
        "content.publish",
        "content",
        "Публикация",
        "Выпуск черновика для учащихся",
        ("content.read",),
        True,
    ),
    _P(
        "content.archive",
        "content",
        "Архивирование",
        "Скрывает материал",
        ("content.read",),
        True,
    ),
    _P(
        "content.import",
        "content",
        "Импорт",
        "Загрузка пакета контента",
        ("content.read",),
        True,
    ),
    _P(
        "content.export",
        "content",
        "Экспорт",
        "Выгрузка пакета контента",
        ("content.read",),
    ),
    _P("content.history.read", "content", "История изменений", "", ("content.read",)),
    _P("analytics.overview", "analytics", "Обзор", "Сводные показатели и графики"),
    _P(
        "analytics.users",
        "analytics",
        "Пользователи",
        "Регистрации и активность",
        ("analytics.overview",),
    ),
    _P(
        "analytics.learning",
        "analytics",
        "Обучение",
        "Предметы, уроки, попытки",
        ("analytics.overview",),
    ),
    _P(
        "analytics.questions",
        "analytics",
        "Вопросы",
        "Точность и пропуски по заданиям",
        ("analytics.overview",),
    ),
    _P(
        "analytics.retention",
        "analytics",
        "Удержание",
        "Возвраты и конверсии",
        ("analytics.overview",),
    ),
    _P(
        "analytics.export",
        "analytics",
        "Экспорт аналитики",
        "CSV агрегатов",
        ("analytics.overview",),
        True,
    ),
    _P("feedback.read", "feedback", "Просмотр обращений", "Входящие отчёты"),
    _P(
        "feedback.manage",
        "feedback",
        "Работа с обращениями",
        "Статус «в работе», заметки, назначение",
        ("feedback.read",),
    ),
    _P(
        "feedback.resolve",
        "feedback",
        "Закрытие обращений",
        "Решено или отклонено",
        ("feedback.read",),
    ),
    _P("invitations.read", "invitations", "Просмотр приглашений", "Ссылки и погашения"),
    _P(
        "invitations.create",
        "invitations",
        "Создание приглашений",
        "",
        ("invitations.read",),
    ),
    _P(
        "invitations.revoke",
        "invitations",
        "Отзыв приглашений",
        "",
        ("invitations.read",),
    ),
    _P("broadcasts.read", "broadcasts", "Просмотр рассылок", "История и статусы"),
    _P(
        "broadcasts.create",
        "broadcasts",
        "Подготовка рассылок",
        "Черновик и аудитория",
        ("broadcasts.read",),
    ),
    _P(
        "broadcasts.test",
        "broadcasts",
        "Тестовая отправка",
        "Только владельцу",
        ("broadcasts.create",),
    ),
    _P(
        "broadcasts.send",
        "broadcasts",
        "Отправка",
        "Запуск рассылки получателям",
        ("broadcasts.read",),
        True,
    ),
    _P(
        "broadcasts.cancel",
        "broadcasts",
        "Отмена",
        "Остановка идущей рассылки",
        ("broadcasts.read",),
    ),
    _P("features.read", "features", "Просмотр функций", "Флаги и аудитории"),
    _P(
        "features.manage",
        "features",
        "Управление функциями",
        "Включение без перевыпуска",
        ("features.read",),
        True,
    ),
    _P("system.health.read", "system", "Состояние системы", "API, БД, задержки"),
    _P(
        "system.errors.read",
        "system",
        "Ошибки",
        "Обезличенные последние ошибки",
        ("system.health.read",),
    ),
    _P(
        "system.maintenance.manage",
        "system",
        "Обслуживание",
        "Режим обслуживания и его сообщение",
        ("system.health.read",),
        True,
    ),
    _P("audit.read", "system", "Журнал аудита", "Действия администраторов", (), True),
)
PERMISSIONS: dict[str, Permission] = {p.key: p for p in _ITEMS}
ALL = frozenset(PERMISSIONS)

PRESETS: dict[str, tuple[str, frozenset[str]]] = {
    "content_editor": (
        "Content Editor",
        frozenset(
            {
                "content.read",
                "content.questions.create",
                "content.questions.edit",
                "content.lessons.create",
                "content.lessons.edit",
                "content.concepts.create",
                "content.concepts.edit",
                "content.history.read",
                "feedback.read",
                "feedback.resolve",
            }
        ),
    ),
    "moderator": (
        "Moderator",
        frozenset(
            {
                "users.read",
                "users.access.grant",
                "users.access.revoke",
                "users.block",
                "users.unblock",
                "users.notes.read",
                "users.notes.write",
                "feedback.read",
                "feedback.manage",
                "feedback.resolve",
            }
        ),
    ),
    "analyst": (
        "Analyst",
        frozenset(
            {
                "analytics.overview",
                "analytics.users",
                "analytics.learning",
                "analytics.questions",
                "analytics.retention",
            }
        ),
    ),
    "support_manager": (
        "Support Manager",
        frozenset(
            {
                "users.read",
                "users.notes.read",
                "users.notes.write",
                "feedback.read",
                "feedback.manage",
                "feedback.resolve",
                "invitations.read",
                "invitations.create",
            }
        ),
    ),
    "broadcast_manager": (
        "Broadcast Manager",
        frozenset(
            {
                "broadcasts.read",
                "broadcasts.create",
                "broadcasts.test",
                "broadcasts.send",
                "broadcasts.cancel",
            }
        ),
    ),
    "full": ("Full Administrator", ALL),
}


def missing(permissions: frozenset[str] | set[str]) -> dict[str, list[str]]:
    """Возвращает права, которым не хватает зависимостей."""
    return {
        key: [r for r in PERMISSIONS[key].requires if r not in permissions]
        for key in sorted(permissions)
        if key in PERMISSIONS
        and any(r not in permissions for r in PERMISSIONS[key].requires)
    }


def effective(granted: set[str] | frozenset[str]) -> frozenset[str]:
    """Оставляет известные права с выполненными зависимостями (по цепочке)."""
    current = {p for p in granted if p in PERMISSIONS}
    while True:
        valid = {
            p for p in current if all(r in current for r in PERMISSIONS[p].requires)
        }
        if valid == current:
            return frozenset(valid)
        current = valid


for _name, _set in PRESETS.values():
    assert not missing(_set), _name
