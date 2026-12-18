# Локальная разработка interviewed.

Подробное руководство разработчика (на русском). Краткий обзор проекта — в
`README.md`; развёртывание — `docs/DEPLOYMENT.md`.

## Требования для macOS

- Python 3.12–3.14 (текущая `.venv` создана на Python 3.14);
- Docker Desktop либо локальный PostgreSQL 17+;
- PyCharm с интерпретатором `<project>/.venv/bin/python`.

## Первый запуск с Docker Desktop

В терминале PyCharm из корня проекта:

```bash
source .venv/bin/activate
python -m pip install -c constraints.txt '.[dev]'
cp -n .env.example .env
docker compose up -d --wait postgres
alembic upgrade head
interview-import-content
uvicorn interview_app.main:app --reload
```

Откройте:

- Swagger UI: <http://127.0.0.1:8000/docs>
- проверка API и БД: <http://127.0.0.1:8000/health>
- каталог: <http://127.0.0.1:8000/api/v1/catalog/subjects>
- теория Python: <http://127.0.0.1:8000/api/v1/catalog/subjects/python/theory>

Остановить dev-базу без удаления данных:

```bash
docker compose stop postgres
```

Команда `docker compose down -v` удаляет локальный volume и данные; не запускайте
её, если данные нужны.

## Локальный PostgreSQL без Docker

Создайте отдельного пользователя и БД, не используя существующую базу проекта:

```sql
CREATE USER interview_app WITH PASSWORD 'выберите_локальный_пароль';
CREATE DATABASE interview_app OWNER interview_app;
```

Укажите в `.env` URL вида:

```dotenv
APP_DATABASE_URL=postgresql+asyncpg://interview_app:пароль@localhost:5432/interview_app
```

Затем выполните `alembic upgrade head` и `interview-import-content`.

## Проверки

Обычные проверки без тестовой БД:

```bash
python source_materials/source_materials/validate.py
ruff check .
ruff format --check .
pytest -m 'not integration'
```

Интеграционные проверки используют только отдельную ephemeral PostgreSQL на
порту `54330`:

```bash
docker compose --profile test up -d postgres-test
export TEST_DATABASE_URL='postgresql+asyncpg://interview_test:change_me_test@localhost:54330/interview_app_test'
pytest -m integration
docker compose --profile test stop postgres-test
```

Интеграционные тесты пересоздают схему только в базе `interview_app_test`.

## Миграции и импорт

После изменения моделей создайте миграцию только на отдельной dev-базе:

```bash
alembic revision --autogenerate -m "описание изменения"
alembic upgrade head
```

Повторяемый импорт:

```bash
interview-import-content --content-root source_materials/source_materials
```

Материалы сначала проверяются `validate.py`. Уже импортированную версию тестового
задания нельзя переписать: измените `version`, чтобы сохранить историю.

## Структура

```text
.
├── alembic/                    # миграции PostgreSQL
├── scripts/                    # служебные команды проекта
├── src/interview_app/
│   ├── api/                    # FastAPI routes
│   ├── core/                   # settings и logging
│   ├── db/                     # SQLAlchemy engine/session/base
│   └── modules/                # catalog, identity, learning, quiz, analytics, mistakes
├── tests/
│   ├── unit/
│   └── integration/
├── source_materials/           # исходные материалы владельца
├── ARCHITECTURE.md
├── docker-compose.yml
└── pyproject.toml
```

Подробные решения описаны в `ARCHITECTURE.md`.

> Примечание для Python 3.14.6: этот интерпретатор игнорирует скрытые `.pth`,
> которые текущие сборщики создают для editable-install. Поэтому команда выше
> использует обычную установку. После изменения backend-кода повторите
> `python -m pip install --no-deps .` либо отметьте каталог `src` как Sources Root
> в PyCharm.

## Запуск на Mac

Команды из корня проекта используют заполненную локальную PostgreSQL и код из
`src`. Переменные действуют в текущем терминале PyCharm.

```bash
source .venv/bin/activate
export APP_DATABASE_URL='postgresql+asyncpg://interview_app:change_me@127.0.0.1:5432/interview_app'
export APP_ENV=development APP_DEV_AUTH=true
alembic upgrade head
uvicorn interview_app.main:app --app-dir src --host 127.0.0.1 --reload
```

### Проверка через Swagger

1. Откройте <http://127.0.0.1:8000/docs>. В `POST /api/v1/auth/dev/login`
   нажмите **Try it out** и отправьте `{"account":1}`. Скопируйте только
   `access_token` в **Authorize → HTTPBearer**.
2. Вызовите `GET /api/v1/users/me` и `GET /api/v1/dashboard`.
   В `GET /api/v1/progress/lessons/py-types` найдите текущую `revision`.
3. В PUT по тому же пути откройте урок с `{"revision":0,"concept_id":"concept-001"}`
   (0 при первом открытии). Чтобы завершить урок, отправьте новую ревизию и
   `"completed":true`. Для снятия отметки используйте `false`.
   При 409 прочитайте урок заново перед повтором.
4. В приватном окне повторите вход под аккаунтом 1. Сравните
   `GET /api/v1/progress/continue` и dashboard. Аккаунт 2 покажет свой прогресс.
   Параметр `subject_id` у continue восстанавливает место в выбранном предмете.
5. Вызовите `POST /api/v1/auth/logout` и проверьте ответ 401 на users/me.
   `logout-all` отзывает все токены текущего аккаунта.

| Переменная | По умолчанию | Назначение |
|---|---|---|
| APP_BOT_TOKEN | пусто | Секрет бота для HMAC. Для dev-входа опционален |
| APP_INIT_DATA_TTL | 300 | Срок свежести initData в секундах |
| APP_SESSION_TTL | 604800 | Время жизни токена в секундах |
| APP_DEV_AUTH | false | Локальные аккаунты 1–1000 в development/test |
| APP_CORS_ORIGINS | [] | JSON-массив разрешённых origin со схемой и портом |

Mini App передаёт `{"initData":"…"}` в POST /api/v1/auth/telegram по HTTPS.
Каждый запуск обменивает подписанную строку один раз. Держите токен в памяти
клиента и передавайте в `Authorization: Bearer …`. Для нового входа после
отзыва сессии снова откройте Mini App.

Полный тест на этом Mac (схема **interview_app_test** будет пересоздана):

```bash
export TEST_DATABASE_URL='postgresql+asyncpg://interview_test:change_me_test@127.0.0.1:5432/interview_app_test'
env APP_DEV_AUTH=false pytest
```

## Проверка теста через Swagger

Запустите backend командой из раздела «Этап 2 на текущем Mac». Все пути ниже
относительны `/api/v1`. В Swagger выполните `POST /auth/dev/login` с
`{"account":1}` и вставьте токен в **Authorize → HTTPBearer**.

1. Откройте `GET /quiz/configurations`. В строках с `subject_id=null` указаны
   пулы всего курса. Доступно 30 основных и 60 дополнительных заданий.
2. В `POST /quiz/attempts` отправьте
   `{"request_key":"c09f779a-b215-4085-a1f2-2a01f673dd55","mode":"exam","subject_id":"python","count":10}`.
   Сохраните возвращённый `id`. Для нового запуска возьмите новый UUID
   (на Mac — `uuidgen`). При сетевом повторе сохраните прежний ключ.
   Без count сервер возьмёт весь доступный пул, без subject_id — все предметы.
   Для дополнительных заданий передайте `"bank":"extra"`.
3. Для следующих операций базовый путь — `/quiz/attempts/{id}`.
   Загрузите `GET …/questions/1`. В `PUT …/questions/1/answer` передайте
   `revision` из попытки, `question_id` из вопроса и `option_id` из
   `options[i].id`. В экзамене вернётся сохранённый выбор. В новой попытке
   с `"mode":"practice"` тот же запрос содержит разбор и ссылку на концепт.
4. Вызовите `PUT …/position` с `{"position":3,"revision":1}`, если был
   ровно один ответ. Так можно пропустить второй вопрос и вернуться к нему.
   `GET /quiz/attempts?status=active` и dashboard доступны с другого устройства
   после входа под тем же аккаунтом. При 409 перечитайте попытку через GET.
5. В `POST …/complete` передайте текущую revision и `"early":true`, если есть
   пропуски. Проверьте `GET …/results` и `GET …/review?offset=0&limit=10`.
   Для повтора используйте `POST …/retake` с новым request_key. Чтобы закрыть
   активную попытку без сдачи, используйте `POST …/abandon` с её ревизией.

## Персональная статистика в Swagger

Из корня проекта в терминале PyCharm выполните команды раздела «Этап 2 на текущем Mac».
Откройте [Swagger](http://127.0.0.1:8000/docs). Все маршруты ниже имеют префикс
`/api/v1` и используют токен из **Authorize → HTTPBearer**.

1. Выполните `POST /auth/dev/login` с телом `{"account":41}` и авторизуйтесь
   полученным `access_token`. У нового аккаунта `GET /statistics/overview` вернёт
   ноль попыток и `accuracy_percent: null`.
2. Прочитайте `GET /progress/lessons/py-types` и передайте полученную ревизию в
   `PUT /progress/lessons/py-types` вместе с `"completed":true`. Вызовите
   `GET /statistics/activity?period=7d&bucket=day&tz=Europe/London`.
   При первом завершении урока за сегодня поле `lesson_completions` увеличится на один.
3. Создайте экзамен из двух вопросов по инструкции этапа 3, с `"count":2` и новым
   `request_key`. Подтвердите один ответ. Найдите попытку в
   `GET /statistics/attempts?status=active`. У неё `answered=1`, `completion_percent=50`,
   а `correct`, `incorrect`, `accuracy_percent` и `final_score` равны `null`.
   В overview увеличится число подтверждений, а число оценённых ответов сохранится.
4. Отправьте `POST /quiz/attempts/{id}/complete` с актуальной `revision` и
   `"early":true`. Откройте `GET /statistics/attempts?status=completed&sort=score`.
   У попытки будет один пропуск и итоговый балл 50% или 0% в зависимости от ответа.
   Разбор доступен в `GET /quiz/attempts/{id}/review`.
5. Сравните `GET /statistics/subjects`, `/statistics/chapters`, `/statistics/questions`
   и `/dashboard`. Для дополнительной практики выберите `bank=extra`. Для проверки
   изоляции войдите под другим локальным аккаунтом и замените токен в Swagger.

| GET-маршрут | Содержимое и параметры |
|---|---|
| `/statistics/overview` | Теория, попытки, ответы, уникальные вопросы, длительность, сопоставимые баллы. `all_banks` суммирует статусы попыток обоих банков |
| `/statistics/subjects`, `/statistics/chapters` | Сравнение всех предметов или глав, включая пустые разделы |
| `/statistics/questions` | Результаты по исходному ID, последняя версия, текущая серия правильных ответов. Фильтр `source_question_id`, страницы `limit` и `offset` |
| `/statistics/attempts` | История обоих банков. Фильтры `bank`, `subject_id`, `mode`, `attempt_type`, `status`, `since` (включительно), `until` (исключительно), `min_score`, `max_score`. Даты старта передаются с часовым смещением. Сортировка `date/score/duration`, направление `descending`, страницы до 100 записей |
| `/statistics/activity`, `/statistics/trends` | Один календарный ряд для графиков. Периоды `7d/30d/90d/all`, интервалы `day/week/month`, часовой пояс IANA в `tz`. Каждый интервал содержит ответы, завершения уроков и тестов, точность и накопленный охват |
| `/statistics/streaks` | Текущая и максимальная серии, число активных дней, последняя дата. Поддерживает `tz` |
| `/statistics/topics` | Слабые и сильные предметы и главы с объёмом выборки, охватом и недавней точностью |

## Повторение ошибок

В терминале PyCharm из корня проекта запустите backend по разделу «Этап 2 на
текущем Mac», включая `alembic upgrade head`. Для текущего каталога доступны
7 уроков, 30 заданий основного банка и 60 дополнительных. Все персональные
маршруты ниже имеют префикс `/api/v1` и требуют Bearer-токен.

| Метод и маршрут | Назначение |
|---|---|
| `GET /mistakes/overview` | Активные, исправленные, число уникальных ошибок, процент исправления, итоги по предметам и две подборки до пяти записей |
| `GET /mistakes` | Фильтры `bank=main/extra`, `status=active/resolved`, `subject_id`, `chapter_id`, `frequent=true`. Пагинация `offset` и `limit` до 100 |
| `GET /mistakes/{question_id}` | Закреплённый текст последней оценённой версии, привязка к теории, счётчики, даты и ссылки на позиции последнего оценённого и неверного ответа |
| `POST /mistakes/reviews` | Новая тренировка. Обязателен UUID `request_key`, опциональны `bank`, `subject_id`, `chapter_id`, `count`, `frequent`, `from_attempt` |
| `GET /catalog/chapters/{chapter_id}/lessons` | Краткое оглавление опубликованной главы |
| `GET /catalog/lessons/{lesson_id}` | Содержимое одного опубликованного урока |

По умолчанию тренировка содержит все доступные активные ошибки основного банка.
Фильтр частых ошибок требует минимум двух неверных ответов на одно задание.
`from_attempt` выбирает неверные ответы конкретной сданной попытки выбранного
банка, включая впоследствии исправленные. Комбинируйте фильтры с `count` для
короткой сессии. Снятые с публикации вопросы видны в истории с
`available=false`. Для пустой или слишком короткой выборки сервер отвечает 422
с фактическим доступным количеством. В dashboard поле `mistakes` относится к основному банку.

### Проверка через Swagger

1. Откройте [Swagger](http://127.0.0.1:8000/docs). Войдите через
   `POST /api/v1/auth/dev/login` с `{"account":41}`. Вставьте `access_token`
   в **Authorize → HTTPBearer**. Откройте `GET /api/v1/mistakes/overview`.
2. Создайте обычную тренировку `POST /api/v1/quiz/attempts` с `"mode":"practice"`
   и `"count":1`. Для каждого нового запуска возьмите `request_key` командой
   `uuidgen`. Подтвердите ответ по инструкции этапа 3. Когда получите
   `feedback.is_correct=false`, проверьте появление `question_id` в
   `GET /api/v1/mistakes?status=active` и сохраните текст правильного варианта.
3. В `POST /api/v1/mistakes/reviews` передайте
   `{"request_key":"<новый UUID>","subject_id":"python","count":1}`. Возьмите
   возвращённый `id`, получите позицию через
   `GET /api/v1/quiz/attempts/{id}/questions/1`. Для проверки на свежем аккаунте с
   одной ошибкой это будет то же задание. После перемешивания используйте ID
   правильного варианта из **текущей** позиции. Подтвердите его в
   `PUT /api/v1/quiz/attempts/{id}/questions/1/answer` с `revision` из попытки.
4. Проверьте `GET /api/v1/mistakes?status=resolved`, сводку и ссылку
   `feedback.theory_url`. Сдайте тренировку с текущей ревизией. В
   `GET /api/v1/statistics/attempts?attempt_type=mistake_review` появится
   результат повторения. Повторный вход под тем же аккаунтом восстановит историю.
5. Для проверки кеша вызовите `GET /api/v1/catalog/lessons/py-types`. Пример
   повторного запроса в терминале (вставьте значение ETag вместе с `W/"…"`):

   ```bash
   curl -i -H 'If-None-Match: W/"вставьте-хеш"' http://127.0.0.1:8000/api/v1/catalog/lessons/py-types
   ```

### Измерения каталога

Локальный macOS, Python 3.14, PostgreSQL, 18 предметов и 7 доступных уроков.
Один прогрев, затем медиана десяти GET через ASGI в одном процессе.
Замер учитывает байты тела до распаковки и SQL-команды приложения, видимые
SQLAlchemy. Установку подключения, протокольные команды драйвера и задержку
внешней сети эти цифры не характеризуют.

| Запрос с Accept-Encoding gzip | Размер тела до → после, байт | SQL до → после | Медиана до → после, мс |
|---|---:|---:|---:|
| Каталог предметов | 6 174 → 1 502 | 5 → 1 | 4,83 → 1,12 |
| Полная теория Python | 88 014 → 25 732 | 5 → 1 | 5,70 → 1,26 |
| Один урок py-types | 3 479 (9 315 без gzip) | 1 | 0,83 |

В каждой серии повторных запросов был прогрет один ресурс. Все десять запросов
повторно использовали его представление. Условные GET теории Python вернули
304, 0 байт тела, один SQL-запрос и медиану 0,99 мс. Результаты зависят от
оборудования, размера каталога, числа пользователей и сетевой задержки БД.

Для воспроизведения после полного набора тестов на подготовленной локальной
тестовой PostgreSQL выполните:

```bash
source .venv/bin/activate
export APP_DATABASE_URL='postgresql+asyncpg://interview_test:change_me_test@127.0.0.1:5432/interview_app_test'
PYTHONPATH=src python scripts/benchmark_catalog.py
```

Цель для небольшой аудитории — хостинг за **$0/месяц**. Проверка актуальных
квот, стоимости исходящего трафика, холодного старта и резервных копий входит
в этап развёртывания. Локальные измерения не устанавливают вместимость бесплатной площадки.

## Административная панель

Панель открывается в обычном браузере по адресу <http://127.0.0.1:8000/admin>.
Для работы нужны PostgreSQL, Python из проектной `.venv` и включённый JavaScript.
Токен Telegram для входа сотрудника не требуется.

### Первый владелец и запуск на macOS

Из каталога проекта в терминале PyCharm выполните команды ниже. Они используют
настройки из имеющегося `.env`. Если файла ещё нет, для локального PostgreSQL
этого проекта на порту 5432 задайте переменную в том же терминале. Когда драйверу
нужен пароль, используйте реквизиты роли из раздела «Локальный PostgreSQL без Docker».

```bash
source .venv/bin/activate
if [[ ! -f .env && -z "${APP_DATABASE_URL:-}" ]]; then
  export APP_DATABASE_URL='postgresql+asyncpg://interview_app@127.0.0.1:5432/interview_app'
fi
python -m pip install -c constraints.txt '.[dev]'
alembic upgrade head
interview-admin owner
uvicorn interview_app.main:app --app-dir src --host 127.0.0.1 --port 8000
```

При первом выполнении `interview-admin owner` дважды введите пароль длиной от
14 до 256 символов. Терминал скрывает ввод. При следующих запусках достаточно
активировать окружение, установить ту же переменную подключения и запустить
Uvicorn. Для новой пустой базы импортируйте исходный курс командой
`interview-import-content`. В существующей базе материалы уже доступны.

| Роль | Доступ |
|---|---|
| Владелец (`owner`) | Обзор, материалы, импорт и экспорт, пользователи, сотрудники и аудит |
| Редактор (`editor`) | Обзор, материалы, импорт и экспорт, аудит |
| Поддержка (`support`) | Обзор и управление пользователями |

Дополнительные учётные записи создаются в том же настроенном окружении командой
`interview-admin <логин> --role editor` или `--role support`. В разделе
«Сотрудники» владелец может приостановить и восстановить доступ. Защита
последнего действующего владельца работает и при одновременных запросах.
Блокировка пользователя отзывает его сессии Mini App. После разблокировки нужен новый вход.

### Как отредактировать и опубликовать материал

1. Войдите в панель. В разделе «Исходные вопросы» найдите номер, текст или
   предмет и перейдите к связанному уроку или заданию.
2. В «Уроках» откройте карточку. Разверните концепт, измените текст, пример,
   таблицу или ссылки. Номера исходных вопросов указываются через запятую.
   Нажмите «Обновить» в мобильном предпросмотре и «Сохранить черновик».
3. Для основной задачи в «Заданиях» укажите `bank-NNN`, номер исходного
   вопроса и ID урока и концепта. Введите 3–5 вариантов с различными ID,
   поясните каждый и выберите один правильный ответ. Для дополнительного
   задания укажите собственный стабильный ID и отметьте «Дополнительная практика».
4. Нажмите «Опубликовать» и подтвердите. Сервер проверит поля, ссылки и
   покрытие. При конфликте версий перечитайте карточку и перенесите изменения.
   Для новой главы сначала задайте доступность «Запланирована», подготовьте в
   ней уроки и задания, затем смените доступность на «Опубликована».
5. Проверьте результат в «Обзоре» и «Журнале действий». Снятие с публикации и
   архивирование скрывают материал у учащихся. Прогресс и версии старых попыток
   сохраняются. Архивный концепт можно восстановить в редакторе урока.

### Импорт и экспорт через браузер

1. Откройте «Импорт и экспорт». Для всего курса оставьте поля экспорта пустыми.
   Для выборки укажите ID предмета (например, `python`) или главы (`chapter-01`).
   Нажмите «Скачать JSON».
2. Для импорта выберите экспортированный JSON или папку
   `source_materials/source_materials`, содержащую `course.json`,
   `questions.json`, `theory/` и `tests/`. При необходимости укажите область
   импорта. Лимит одного пакета — 8 МиБ.
3. Нажмите «Проверить изменения». Предпросмотр выполняет проверки в PostgreSQL
   с откатом, выводит количества добавлений, изменений и совпадений и первые
   изменённые карточки. «Подтвердить импорт» применяет проверенный пакет одной
   транзакцией. Если база изменилась после проверки, выполните её снова.
4. При внешнем редактировании сохраняйте ID и поле `bases` из свежего экспорта.
   При изменении опубликованного урока или задания увеличьте `version`.
   Конфликт с новым черновиком или редакцией требует свежей выгрузки и
   согласования правок. Пропущенные в пакете карточки сохраняются.

Рабочие публикации и черновики хранятся в БД. Исходные файлы на диске меняются
отдельно. После первой правки в панели CLI импорта тоже проверяет редакционные
конфликты. Экспорт содержит учебный контент, статусы и черновики без аккаунтов
и прогресса. Для восстановления истории попыток, старых версий заданий и журнала
нужна резервная копия PostgreSQL.

## React Mini App и локальный визуальный стенд

Рабочий клиент находится в `frontend/`. Для разработки нужны Node.js 24 LTS с
npm, Python из проектной `.venv` с группой зависимостей `dev` и команды
`initdb` и `pg_ctl` из локальной установки PostgreSQL. На macOS откройте два
встроенных терминала PyCharm в корне проекта.

**Терминал 1** запускает персональный API на loopback-порту 8178.

```bash
source .venv/bin/activate
python frontend/dev/preview.py
```

Стенд создаёт временный кластер PostgreSQL в закрытом каталоге, импортирует
существующий курс и готовит историю одного демонстрационного аккаунта.
Клиент входит сам через `/auth/dev/login` (локальный аккаунт 801 с историей);
второй учащийся открывается в другой вкладке по `/?dev_account=802`.
Подключение к БД задаёт сам процесс. Ctrl+C останавливает кластер и освобождает
его каталог. При следующем запуске история создаётся заново.

**Терминал 2** запускает клиент.

```bash
cd frontend
export PATH="$PWD/.tools/node/bin:$PATH"
npm ci
npm run dev
```

Откройте [локальный Mini App](http://127.0.0.1:5173). Путь `.tools/node/bin`
используется при наличии проектной копии Node. При установленной системной
Node.js 24 достаточно обычного `npm`. Для проверки откройте урок, выберите
второй раздел, вернитесь к чтению, затем пройдите короткую тренировку и экзамен.
Тема, анимации и тактильный отклик доступны через аватар. В панели вкладок
работают нажатия, горизонтальный жест, стрелки, Home и End.

Проверки выполняются из `frontend/` при запущенных двух процессах.

```bash
npm run build
npm run lint
npm test
npx playwright install chromium webkit ffmpeg
npm run test:e2e
node qa/capture.mjs
```

Сборка создаётся в `frontend/dist/`. Браузерные проверки и съёмка сверяют
маркер одноразовой базы перед изменением попыток. Образцы экранов и запись
жеста находятся в `frontend/screenshots/`. Контракты можно обновить из корня
проекта командой `PYTHONPATH=src .venv/bin/python frontend/scripts/contracts.py`.

## Авторизация Mini App

1. Telegram открывает Mini App; `telegram-web-app.js` заполняет `Telegram.WebApp.initData`.
2. `AuthGate` отправляет исходную строку в `POST /api/v1/auth/telegram`.
   Backend проверяет HMAC с `APP_BOT_TOKEN`, `auth_date` и `APP_INIT_DATA_TTL`,
   создаёт или обновляет пользователя и один раз возвращает bearer-токен.
3. Токен хранится в `sessionStorage` вкладки: перезагрузка восстанавливает сессию
   без нового обмена. После закрытия Mini App нужен новый запуск.
4. На 401 клиент один раз пробует войти снова; если строка уже использована,
   показывает «Сессия завершилась». Секреты бота в клиент не попадают.

Переменные: backend — таблица выше (`APP_BOT_TOKEN`, `APP_INIT_DATA_TTL`,
`APP_SESSION_TTL`, `APP_DEV_AUTH`, `APP_ENV`); frontend — только необязательный
`VITE_DEV_ACCOUNT` (номер локального аккаунта, действует лишь в `npm run dev`).
Production-сборка (`npm run build`) не содержит dev-входа.

Полная проверка (стенд и `npm run dev` запущены, см. выше):

```bash
cd frontend && export PATH="$PWD/.tools/node/bin:$PATH"
npm run build && npm run lint && npm test
PLAYWRIGHT_BROWSERS_PATH=/tmp/interview-playwright npm run test:e2e
cd .. && .venv/bin/ruff check . && .venv/bin/ruff format --check .
export TEST_DATABASE_URL='postgresql+asyncpg://interview_test:change_me_test@127.0.0.1:5432/interview_app_test'
env APP_DEV_AUTH=false .venv/bin/pytest
.venv/bin/python source_materials/source_materials/validate.py
```

## Учебный контент 800/800

Опубликовано 800/800 основных заданий: 147 уроков, 581 концепт, 18 предметов,
29 глав. Ещё 60 заданий дополнительной практики есть только в Python. Теория
и тесты лежат в `source_materials/source_materials/{theory,tests}/*.json`.

Применить контент к своей dev-базе (повторяемо, существующие данные не удаляются):

```bash
.venv/bin/python source_materials/source_materials/validate.py --release
.venv/bin/interview-import-content --content-root source_materials/source_materials
```

Повторный импорт тех же файлов ничего не меняет. Если файл расходится с уже
импортированным заданием, импорт останавливается с «Конфликтом»: перед
изменением проверяемого текста поднимите `version`.

Работа с контентом (`scripts/content_pipeline.py`):

```bash
.venv/bin/python scripts/content_pipeline.py status        # сводка покрытия (локальный файл)
.venv/bin/python scripts/content_pipeline.py check chapter-NN   # черновик: схема, примеры, позиции
.venv/bin/python scripts/content_pipeline.py bias          # доля «верный вариант самый длинный»
.venv/bin/pytest -m content                                # исполнить все Python-примеры курса
```

## Telegram

Бот, кнопка меню, webhook, ссылки запуска и проверка на устройствах описаны в
[`docs/TELEGRAM.md`](docs/TELEGRAM.md). Коротко:

- бот работает через `POST /api/v1/telegram/webhook` того же FastAPI, без
  отдельного процесса;
- настройка бота: `python scripts/telegram_setup.py`, нужны `APP_BOT_TOKEN` и
  `APP_WEBAPP_URL`;
- проверка без развёртывания: `npm run build` → `vite preview` (порт 4173,
  прокси `/api/v1`) → бесплатный туннель `cloudflared`.

## Безопасность и производительность

- Результаты: [`docs/SECURITY.md`](docs/SECURITY.md) и
  [`docs/PERFORMANCE.md`](docs/PERFORMANCE.md).
- Новые переменные: `APP_ALLOWED_HOSTS` (в production обязательна, без `*`),
  `APP_MAX_BODY_BYTES`, `APP_WRITE_RATE_LIMIT`, `APP_LOGIN_RATE_LIMIT`.
- Нагрузка, только локально и на тестовой базе:
  `python scripts/load_test.py --users 50 --token <APP_BOT_TOKEN стенда>`.
- CI: `../.github/workflows/interviewed-ci.yml` в корне репозитория (`docs/CI_CD.md`).
- Пакет в `.venv` установлен обычной установкой: после изменений в `src`
  выполните `.venv/bin/python -m pip install --no-deps .`, иначе консольные
  команды (`interview-import-content`, `interview-admin`) возьмут старую копию.
  Editable-режим здесь не работает: macOS ставит флаг `hidden` на файлы
  `.venv`, а Python 3.14 пропускает скрытые `.pth`. Тесты и
  `uvicorn --app-dir src` используют `src` напрямую.

## interviewed. и Gode Mode

- Владелец: `APP_OWNER_TELEGRAM_ID=<ваш числовой ID>` в приватном `.env`
  (не коммитить). После входа через Telegram появится пятая вкладка «Gode Mode».
- Администраторы назначаются в Gode Mode по Telegram ID и получают вкладку
  «Admin» с разрешёнными разделами.
- Документация: [`docs/GODE_MODE.md`](docs/GODE_MODE.md),
  [`docs/ADMIN_PERMISSIONS.md`](docs/ADMIN_PERMISSIONS.md),
  [`docs/CONTENT_MANAGEMENT.md`](docs/CONTENT_MANAGEMENT.md).
- Новые переменные: `APP_OWNER_TELEGRAM_ID`, `APP_BOT_USERNAME`,
  `APP_BROADCAST_WORKER` (по умолчанию `false`), `APP_BROADCAST_RATE`.
- Миграции: `alembic upgrade head` (две новые ревизии этапа 12.1).
- Хранение журнала: `.venv/bin/python scripts/audit_retention.py --days 365 [--apply]`.
- Локальный стенд (`frontend/dev/preview.py`) использует тестовый токен и
  тестового владельца; рассылки там не отправляются.

## Готовность к production

- Развёртывание, копии, откат, эксплуатация, хостинг: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).
- GitHub, CI/CD, релизы, Dependabot, pre-commit: [`docs/CI_CD.md`](docs/CI_CD.md).
- Чек-листы владельца и приёмка в Telegram: [`docs/PRODUCTION_CHECKLIST.md`](docs/PRODUCTION_CHECKLIST.md).
- Быстрая проверка образа:
  ```bash
  docker build -t interviewed:local .
  cp deploy/prod.env.example .env.production   # заполнить
  docker compose -f compose.prod.yml --env-file .env.production up -d db
  docker compose -f compose.prod.yml --env-file .env.production run --rm migrate
  docker compose -f compose.prod.yml --env-file .env.production run --rm import
  docker compose -f compose.prod.yml --env-file .env.production up -d app
  ```
