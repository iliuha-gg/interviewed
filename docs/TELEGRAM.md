# Telegram: бот, Mini App и проверка на устройствах

Состояние: реализация этапа 11 готова и проверена в браузерах с заглушкой SDK.
Проверка в настоящем Telegram ждёт бота и HTTPS-адрес от владельца (шаги ниже).

## Как устроено

- **Mini App.** Подключён официальный SDK `telegram-web-app.js`.
  - `ready()`, `expand()` и `disableVerticalSwipes()` (с 7.7) вызываются при старте.
  - Тема, safe area, content safe area и высота окна обновляются по событиям
    `themeChanged`, `viewportChanged`, `safeAreaChanged` и `contentSafeAreaChanged`.
  - Цвет шапки и фона Telegram совпадает с темой: `setHeaderColor` (с 6.9),
    `setBackgroundColor` (с 6.1).
  - Есть нативная BackButton и HapticFeedback (с 6.1). Каждая возможность
    проверяется через `isVersionAtLeast`, без SDK приложение работает как сайт.
- **Вход.** Исходная строка `initData` уходит в `POST /api/v1/auth/telegram`.
  - Сервер проверяет HMAC токеном бота, срок `auth_date` (`APP_INIT_DATA_TTL`) и
    однократность строки, затем выдаёт bearer-сессию (`APP_SESSION_TTL`).
  - `initDataUnsafe` и идентификаторы из тела запроса не используются.
- **Бот.** Отдельного процесса и aiogram нет. Telegram шлёт обновления в
  `POST /api/v1/telegram/webhook` того же FastAPI.
  - Запрос без верного заголовка `X-Telegram-Bot-Api-Secret-Token` получает 401.
    Секрет выводится из токена (HMAC), отдельная переменная не нужна.
  - На `/start` бот отвечает прямо в ответе webhook (метод `sendMessage`)
    сообщением с кнопкой Mini App.
- **Ссылки запуска.** Поддерживаются `t.me/<bot>/<app>?startapp=…` и
  `t.me/<bot>?start=…`. Значения: `lesson_<id>`, `subject_<id>`, `chapter_<id>`,
  `theory`, `tests`, `exam`, `stats`, `mistakes`, `profile`.
  - Принимаются только `[A-Za-z0-9_-]{1,64}`, остальное игнорируется.
  - Экран открывается поверх главной, «Назад» возвращает на неё.
- **MainButton** не используется: кнопки действий уже встроены в дизайн
  этапов 7–8, дублировать их нативной кнопкой значило бы менять интерфейс.

## Переменные окружения (backend)

| Переменная | Назначение |
| --- | --- |
| `APP_BOT_TOKEN` | токен от @BotFather. Только в окружении сервера, не в Git и не во frontend |
| `APP_WEBAPP_URL` | HTTPS-адрес Mini App, например `https://xxxx.trycloudflare.com/` |
| `APP_INIT_DATA_TTL` | срок годности initData в секундах (по умолчанию 300) |
| `APP_SESSION_TTL` | срок сессии в секундах (по умолчанию 7 дней) |
| `APP_DEV_AUTH` | `false` при проверке в Telegram |
| `APP_OWNER_TELEGRAM_ID` | числовой Telegram ID владельца (Gode Mode). Только в приватном `.env` или окружении сервера; пусто — владельца нет |
| `APP_BOT_USERNAME` | имя бота без `@` для ссылок-приглашений `t.me/<bot>?start=invite_…` |
| `APP_BROADCAST_WORKER` | `true` — отправлять рассылки из процесса API (по умолчанию `false`) |
| `APP_BROADCAST_RATE` | сообщений в секунду при рассылке, 1–30 (по умолчанию 20) |

Frontend секретов не получает.

## Шаги владельца (нужен ваш аккаунт Telegram)

1. **Бот.** В @BotFather: `/newbot` → имя и username → сохранить токен в
   менеджере паролей. Токен никуда не вставлять, кроме переменной
   окружения сервера.
2. **HTTPS-адрес без развёртывания** (бесплатно, без регистрации):
   ```bash
   brew install cloudflared
   cloudflared tunnel --url http://127.0.0.1:4173   # выдаст https://<имя>.trycloudflare.com
   ```
   Адрес меняется при каждом запуске туннеля. Тогда повторите шаги 3–4.
3. **Backend на dev-базе** (терминал 1, из корня проекта):
   ```bash
   export APP_DATABASE_URL='postgresql+asyncpg://interview_app:change_me@127.0.0.1:5432/interview_app'
   export APP_ENV=development APP_DEV_AUTH=false
   export APP_BOT_TOKEN='<токен>' APP_WEBAPP_URL='https://<имя>.trycloudflare.com/'
   .venv/bin/uvicorn interview_app.main:app --app-dir src --host 127.0.0.1 --port 8000
   ```
4. **Production-сборка за туннелем** (терминал 2):
   ```bash
   cd frontend && export PATH="$PWD/.tools/node/bin:$PATH"
   npm run build && TUNNEL_HOST=<имя>.trycloudflare.com npx vite preview
   ```
   `vite preview` отдаёт `dist` на порту 4173 и проксирует `/api/v1` на
   `API_ORIGIN`, по умолчанию `http://127.0.0.1:8000`. Mini App и API живут на
   одном HTTPS-origin, CORS не нужен.
5. **Команды, кнопка меню и webhook** (терминал 3, те же
   `APP_BOT_TOKEN` и `APP_WEBAPP_URL`):
   ```bash
   .venv/bin/python scripts/telegram_setup.py --dry-run   # показать вызовы
   .venv/bin/python scripts/telegram_setup.py             # применить
   .venv/bin/python scripts/telegram_setup.py --info      # проверить webhook
   ```
   Скрипт вызывает `setMyCommands` («Открыть interviewed.»),
   `setChatMenuButton` (web_app, «interviewed.»), `setMyShortDescription`,
   `setMyDescription` и `setWebhook` с секретом. Токен не печатается.
6. **Ссылки `t.me/<bot>/<app>?startapp=…`** (по желанию): в @BotFather
   `/newapp` → выбрать бота → указать тот же HTTPS-адрес и короткое имя.
   Для обычного запуска хватает кнопки меню и `/start`.

Остановить: `--remove-webhook`, затем закрыть туннель.

## Production (этап 14)

Mini App и API обслуживает один контейнер на HTTPS-домене хостинга
(`docs/DEPLOYMENT.md`). Туннель и `vite preview` нужны только для проверки до
развёртывания. После развёртывания запустите `telegram_setup.py` с
`APP_WEBAPP_URL=https://<домен>/` и тем же `APP_BOT_TOKEN`: webhook укажет на
`https://<домен>/api/v1/telegram/webhook`. Страницы Mini App разрешено
открывать только во фрейме `web.telegram.org` (CSP `frame-ancestors`);
мобильные и desktop-клиенты используют WebView и это ограничение не затрагивает.
Чек-лист приёмки — `docs/PRODUCTION_CHECKLIST.md`.

## Брендинг interviewed. в @BotFather (вручную)

Скрипт задаёт команды, кнопку меню и описания. Остальное меняет только владелец:

1. `/setname` → `interviewed.` (отображаемое имя; username бота менять не нужно).
2. `/setuserpic` → загрузить символ из `frontend/public/favicon.svg`,
   экспортированный в PNG 512×512 (чёрный скруглённый квадрат, белая «i»,
   золотая точка).
3. `/setabouttext` и `/setdescription` — при желании проверить тексты,
   установленные скриптом (`Get ready. Get interviewed.`).
4. Для Mini App (`/myapps` → приложение): название `interviewed.`, та же иконка.
5. `APP_BOT_USERNAME=<username без @>` — чтобы панель «Приглашения» строила ссылки.

Внутренние имена (пакет `interview_app`, таблицы, пути API, переменные `APP_*`)
не переименовывались.

## Чек-лист на устройствах

Отметьте устройство и версию Telegram (iOS, Android, Desktop). Все пункты
требуют участия владельца.

- [ ] `/start` в боте показывает сообщение с кнопкой; кнопка меню «Тренажёр» видна.
- [ ] Mini App открывается без экрана входа, на главной ваше имя.
- [ ] Шапка Telegram в цвет темы, контент не под вырезом и не под панелью
      жестов.
- [ ] Открыть урок, прочитать, отметить пройденным; нативная «Назад»
      возвращает к главе; свайп вниз внутри урока не закрывает приложение.
- [ ] Тренировка: ответить на вопросы, увидеть объяснения, завершить.
- [ ] Экзамен: ответы скрыты до конца, результат после завершения.
- [ ] «Ошибки»: вопросы из тренировки появились; повторить один.
- [ ] Статистика: попытки и точность обновились.
- [ ] Закрыть Mini App, открыть снова: прогресс и попытки на месте.
- [ ] Сменить тему Telegram (светлая ↔ тёмная) при открытом приложении;
      проверить темы «Светлая», «Тёмная» и «Системная» в профиле.
- [ ] Поле ввода (если есть) поднимает клавиатуру, контент не прыгает,
      клавиатура закрывается.
- [ ] Ссылка `https://t.me/<bot>?start=stats` открывает статистику через кнопку.
- [ ] Второй аккаунт Telegram (другое устройство или аккаунт): чистый прогресс,
      данных первого аккаунта не видно.
- [ ] Офлайн: включить авиарежим при открытом приложении — видно «Нет
      подключения», после восстановления работа продолжается.
