# Запуск interviewed.: чек-листы

Отмечайте пункты по мере выполнения. Разделы 1–3 требуют доступа владельца
к аккаунтам Telegram, хостинга и базы данных.

## 1. Telegram (@BotFather)

- [ ] Бот создан (`/newbot`), токен сохранён в менеджере паролей.
- [ ] `/setname` → `interviewed.`
- [ ] `/setuserpic` → PNG 512×512 из `frontend/public/favicon.svg`.
- [ ] Описание, команды и кнопка меню — `scripts/telegram_setup.py` после
      развёртывания (нужны `APP_BOT_TOKEN` и `APP_WEBAPP_URL`).
- [ ] `/newapp` (по желанию, для ссылок `t.me/<bot>/<app>`): тот же HTTPS-адрес.
- [ ] Узнать свой числовой Telegram ID (например, у @userinfobot) — для
      `APP_OWNER_TELEGRAM_ID`. Username для этого не подходит.

## 2. Хостинг (рекомендация — `docs/DEPLOYMENT.md`, раздел 12)

- [ ] Neon: аккаунт → проект (регион Frankfurt) → строка подключения.
      В `APP_DATABASE_URL` замените `postgresql://` на `postgresql+asyncpg://`
      и добавьте `?ssl=require` (параметр `sslmode` asyncpg не понимает).
- [ ] Fly.io: аккаунт, `flyctl auth login`, `fly launch --no-deploy` в каталоге
      проекта, `fly.toml` по образцу из `docs/DEPLOYMENT.md`.
- [ ] Секреты: `fly secrets set APP_DATABASE_URL=... APP_BOT_TOKEN=...
      APP_OWNER_TELEGRAM_ID=... APP_WEBAPP_URL=https://<app>.fly.dev/
      APP_ALLOWED_HOSTS='["<app>.fly.dev"]' APP_BOT_USERNAME=...
      APP_BROADCAST_WORKER=true`.
- [ ] Копия базы перед каждым развёртыванием (`scripts/db_backup.sh`).
- [ ] `fly deploy` → `/health/ready` = 200 → `fly ssh console -C "entrypoint import-content"`.
- [ ] `telegram_setup.py` с production-адресом.

## 3. Переменные production (без значений)

`APP_ENV=production`, `APP_DATABASE_URL`, `APP_BOT_TOKEN`, `APP_WEBAPP_URL`,
`APP_ALLOWED_HOSTS`, `APP_OWNER_TELEGRAM_ID`, `APP_BOT_USERNAME`,
`APP_BROADCAST_WORKER`, `FORWARDED_ALLOW_IPS`; по необходимости
`APP_DATABASE_POOL_SIZE`, `APP_BROADCAST_RATE`, `APP_LOG_LEVEL`. В образе уже
заданы `APP_STATIC_DIR`, `APP_LOG_FORMAT=json`, `APP_VERSION`.

## 4. Перед запуском

- [ ] CI зелёный на GitHub для выпускаемого коммита/тега.
- [ ] `/health/live` показывает ожидаемую версию, `/health/ready` = 200.
- [ ] `/docs` и `/api/v1/auth/dev/login` отвечают 404.
- [ ] Запрос с чужим `Host` → 400.
- [ ] Копия базы сделана и пробно восстановлена в отдельную базу.
- [ ] Owner ID задан только в секретах хостинга.

## 5. Приёмка в настоящем Telegram

Для каждого пункта: устройство (iOS / Android / Desktop / Web), версия
Telegram, результат. Не отмечайте пункт без реальной проверки.

**Вход и роли**
- [ ] Первый вход нового пользователя (initData), регистрация.
- [ ] Повторный вход; сессия сохраняется при повторном открытии.
- [ ] Владелец: 5-я вкладка «Gode Mode».
- [ ] Администратор: вкладка «Admin» только с выданными разделами.
- [ ] Обычный пользователь: 4 вкладки, `/control` недоступен.
- [ ] Отзыв прав администратора: на следующем действии раздел исчезает.

**Доступ**
- [ ] Ссылка-приглашение `t.me/<bot>?start=invite_…` даёт доступ.
- [ ] Режим «по заявке»: заявка, уведомление владельцу, одобрение.
- [ ] Режим обслуживания: сообщение пользователю, владелец проходит.

**Обучение**
- [ ] Уроки и примеры кода (прокрутка, перенос строк).
- [ ] Тренировка: ответ, разбор, «Сообщить об ошибке».
- [ ] Экзамен: старт, завершение, результаты.
- [ ] Статистика и работа над ошибками.
- [ ] Обратная связь приходит во «Входящие».
- [ ] Рассылка: тест владельцу, затем на «Выбранные» (свой второй аккаунт).

**Интерфейс**
- [ ] Светлая, тёмная и системная тема (смена темы Telegram на лету).
- [ ] Liquid Glass: перетаскивание по вкладкам, линза, тактильный отклик.
- [ ] Уменьшение движения (настройка ОС).
- [ ] Клавиатура не перекрывает поля ввода.
- [ ] Viewport Telegram и безопасные зоны (вырез, жесты).

**Платформы и сеть**
- [ ] iOS, Android, Telegram Desktop.
- [ ] Обрыв сети во время теста → восстановление без потери ответа.
- [ ] Повторное открытие после сворачивания.
- [ ] Холодный старт после простоя (время до первого экрана).
