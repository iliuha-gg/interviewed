# Права администраторов

Реестр в коде: `src/interview_app/modules/control/permissions.py` (43 права,
8 групп). Таблица ниже сгенерирована из реестра 10.12.2026.

## Принципы

- Запрещено всё, что не разрешено явно. Каждый маршрут объявляет права
  зависимостью `allow(...)`, `any_of(...)` или `owner_only`
  (`api/routes/control/deps.py`). Неизвестное имя права — ошибка при импорте.
- Роль и права читаются из PostgreSQL при каждом запросе, а не из JWT. Отзыв,
  приостановка или истечение срока действуют со следующего запроса.
- Зависимости явные: право без своих зависимостей не действует (`effective()`),
  а API отклоняет такой набор с 422 и списком недостающих прав.
- Права владельца не назначаются никому: администраторы, наборы прав, политика
  доступа, настройки владельца. Приглашения никогда не выдают прав администратора.
- Отказ администратору и любой отказ на изменение записываются в журнал
  (`authorization.denied`).

## Жизненный цикл администратора

`pending` (назначен, ещё не входил) → `active` (первый вход с проверенной
подписью initData) → `suspended` / `expired` (по сроку) / `revoked`. Повторное
назначение отозванного переиспользует строку; дубликаты исключены первичным
ключом по Telegram ID. Изменения прав защищены ревизией (409 при гонке).

## Наборы прав

Изменение набора не меняет уже назначенных администраторов. Применение набора —
отдельное действие: сначала пробный прогон с перечнем добавляемых и снимаемых
прав по каждому администратору, затем подтверждение.

## Права по группам

### Пользователи

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `users.read` | Просмотр пользователей — Список, профиль, прогресс | — |  |
| `users.access.grant` | Выдача доступа — Одобрение заявок, бета-доступ, срок доступа | `users.read` |  |
| `users.access.revoke` | Отзыв доступа — Отзыв доступа и бета-доступа | `users.read` |  |
| `users.block` | Блокировка — Блокирует вход в приложение | `users.read` | да |
| `users.unblock` | Разблокировка — Снимает блокировку | `users.read` |  |
| `users.notes.read` | Чтение заметок — Служебные заметки о пользователе | `users.read` |  |
| `users.notes.write` | Запись заметок — Добавление служебных заметок | `users.notes.read` |  |
| `users.export` | Экспорт пользователей — CSV без токенов и сессий | `users.read` | да |

### Content Studio

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `content.read` | Просмотр контента — Каталог, карточки, черновики | — |  |
| `content.questions.create` | Создание заданий | `content.read` |  |
| `content.questions.edit` | Правка заданий — Черновики заданий | `content.read` |  |
| `content.lessons.create` | Создание уроков | `content.read` |  |
| `content.lessons.edit` | Правка уроков — Черновики уроков | `content.read` |  |
| `content.concepts.create` | Создание концептов | `content.lessons.edit` |  |
| `content.concepts.edit` | Правка концептов — Концепты внутри урока | `content.lessons.edit` |  |
| `content.publish` | Публикация — Выпуск черновика для учащихся | `content.read` | да |
| `content.archive` | Архивирование — Скрывает материал | `content.read` | да |
| `content.import` | Импорт — Загрузка пакета контента | `content.read` | да |
| `content.export` | Экспорт — Выгрузка пакета контента | `content.read` |  |
| `content.history.read` | История изменений | `content.read` |  |

### Аналитика

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `analytics.overview` | Обзор — Сводные показатели и графики | — |  |
| `analytics.users` | Пользователи — Регистрации и активность | `analytics.overview` |  |
| `analytics.learning` | Обучение — Предметы, уроки, попытки | `analytics.overview` |  |
| `analytics.questions` | Вопросы — Точность и пропуски по заданиям | `analytics.overview` |  |
| `analytics.retention` | Удержание — Возвраты и конверсии | `analytics.overview` |  |
| `analytics.export` | Экспорт аналитики — CSV агрегатов | `analytics.overview` | да |

### Обратная связь

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `feedback.read` | Просмотр обращений — Входящие отчёты | — |  |
| `feedback.manage` | Работа с обращениями — Статус «в работе», заметки, назначение | `feedback.read` |  |
| `feedback.resolve` | Закрытие обращений — Решено или отклонено | `feedback.read` |  |

### Приглашения

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `invitations.read` | Просмотр приглашений — Ссылки и погашения | — |  |
| `invitations.create` | Создание приглашений | `invitations.read` |  |
| `invitations.revoke` | Отзыв приглашений | `invitations.read` |  |

### Рассылки

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `broadcasts.read` | Просмотр рассылок — История и статусы | — |  |
| `broadcasts.create` | Подготовка рассылок — Черновик и аудитория | `broadcasts.read` |  |
| `broadcasts.test` | Тестовая отправка — Только владельцу | `broadcasts.create` |  |
| `broadcasts.send` | Отправка — Запуск рассылки получателям | `broadcasts.read` | да |
| `broadcasts.cancel` | Отмена — Остановка идущей рассылки | `broadcasts.read` |  |

### Функции

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `features.read` | Просмотр функций — Флаги и аудитории | — |  |
| `features.manage` | Управление функциями — Включение без перевыпуска | `features.read` | да |

### Система

| Право | Назначение | Требует | Чувствительное |
|---|---|---|---|
| `system.health.read` | Состояние системы — API, БД, задержки | — |  |
| `system.errors.read` | Ошибки — Обезличенные последние ошибки | `system.health.read` |  |
| `system.maintenance.manage` | Обслуживание — Режим обслуживания и его сообщение | `system.health.read` | да |
| `audit.read` | Журнал аудита — Действия администраторов | — | да |

## Встроенные наборы

| Набор | Прав | Состав |
|---|---|---|
| Content Editor (`content_editor`) | 10 | `content.concepts.create`, `content.concepts.edit`, `content.history.read`, `content.lessons.create`, `content.lessons.edit`, `content.questions.create`, `content.questions.edit`, `content.read`, `feedback.read`, `feedback.resolve` |
| Moderator (`moderator`) | 10 | `feedback.manage`, `feedback.read`, `feedback.resolve`, `users.access.grant`, `users.access.revoke`, `users.block`, `users.notes.read`, `users.notes.write`, `users.read`, `users.unblock` |
| Analyst (`analyst`) | 5 | `analytics.learning`, `analytics.overview`, `analytics.questions`, `analytics.retention`, `analytics.users` |
| Support Manager (`support_manager`) | 8 | `feedback.manage`, `feedback.read`, `feedback.resolve`, `invitations.create`, `invitations.read`, `users.notes.read`, `users.notes.write`, `users.read` |
| Broadcast Manager (`broadcast_manager`) | 5 | `broadcasts.cancel`, `broadcasts.create`, `broadcasts.read`, `broadcasts.send`, `broadcasts.test` |
| Full Administrator (`full`) | 43 | все права |
