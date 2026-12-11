# GitHub, CI и CD

## 1. Репозиторий

Проект — каталог `telegram_interview_app` публичного репозитория
`github.com/iliuha-gg/Illia_Hryb_Projects` (ветка `main`). GitHub читает workflow
только из корня репозитория, поэтому они лежат в `../.github/workflows/interviewed-*.yml`
и `../.github/dependabot.yml`, запускаются только при изменениях
`telegram_interview_app/**` и выполняют команды в этом каталоге. Стандартные
GitHub-hosted runners для публичных репозиториев бесплатны.

Перед каждым коммитом:

```bash
git status --short                      # только намеренные файлы
pre-commit run -c telegram_interview_app/.pre-commit-config.yaml --all-files   # из корня
```

## 2. Работа с ветками

```bash
git switch -c feature/<кратко>        # или fix/<кратко>
git push -u origin feature/<кратко>
gh pr create --fill                    # или кнопка на GitHub
```

PR сливается в `main` после зелёного CI (squash merge). Обязательного
ревьюера нет — одиночная разработка.

## 3. Настройки GitHub (вручную)

| Где | Что |
|---|---|
| Settings → Branches / Rules → `main` | Require PR; Require status checks: `backend`, `frontend`, `e2e`, `docker`, `audit`; Block force pushes. Без «Required approvals». Правила для приватных репозиториев на бесплатном плане могут быть недоступны — тогда соблюдайте процесс вручную |
| Settings → Environments → `production` | Required reviewers: вы (ручное подтверждение каждого развёртывания); Deployment branches and tags: `main`, `interviewed-v*` |
| Settings → Secrets and variables → Actions | Секреты окружения `production`: `DEPLOY_HOOK_URL` (этап 14). Переменные: `PRODUCTION_URL`, `DEPLOY_ENABLED=false` |
| Settings → Code security | Dependabot alerts и security updates — включить; Secret scanning / push protection — доступны для публичных репозиториев, для приватных зависят от плана |

Секреты приложения (`APP_BOT_TOKEN`, `APP_DATABASE_URL`, `APP_OWNER_TELEGRAM_ID`)
хранятся у хостинга, не в GitHub: CI их не использует.

## 4. CI (`.github/workflows/interviewed-ci.yml`)

| Задание | Что делает | Время (оценка) |
|---|---|---|
| `backend` | PostgreSQL 18, `pip install -c constraints.txt .[dev]`, ruff, format, `validate.py --release`, `alembic upgrade head` + `alembic check`, pytest (включая тест контента) | ≈ 5 мин |
| `frontend` | `npm ci`, ESLint, `tsc`, Vitest, `vite build` | ≈ 2 мин |
| `e2e` | стенд `preview.py` (одноразовый кластер, тестовый токен, поддельный SDK, Bot API не вызывается), Playwright Chromium + WebKit; отчёт при сбое, 7 дней | ≈ 7 мин |
| `docker` | сборка образа (не публикуется), миграции, импорт, `/health/ready`, `/health/live`, заголовки, uid, корректная остановка, Trivy (исправимые HIGH/CRITICAL) | ≈ 5 мин |
| `audit` | `pip-audit` по `constraints.txt`, `npm audit --omit=dev` | ≈ 1 мин |

Запуск: push в `main`, теги `interviewed-v*`, pull request (при изменениях проекта), вручную. Права — `contents: read`;
секреты не используются, поэтому PR из форков безопасны (`pull_request`, не
`pull_request_target`). Устаревшие прогоны PR отменяются. Действия закреплены
на SHA. `interviewed-codeql.yml` работает только в публичном репозитории (для приватного
нужна платная лицензия Code Security).

Workflow проверяются `actionlint` (с shellcheck).

### Расход минут

Около 20 оплачиваемых минут на прогон (задания округляются вверх). При
40 прогонах в месяц ≈ 800 минут. Приватный репозиторий на GitHub Free:
включено $12 вычислений в месяц ≈ 2000 минут Linux 2-core по $0,006
(docs.github.com, 10.12.2026); публичный — бесплатно. Хранилище артефактов —
500 МБ, кэш — 10 ГБ на репозиторий. Если минут не хватает: запускать `e2e`
и `docker` только для PR в `main` и тегов.

### Если CI упал

Actions → прогон → задание → шаг с ошибкой. Для `e2e` скачать артефакт
`playwright-report` (`npx playwright show-report`). Повторить локально:
команды задания из `interviewed-ci.yml` (раздел 4 `docs/DEPLOYMENT.md` для Docker).

## 5. Релизы

Семантическое версионирование с префиксом проекта (репозиторий общий):
`interviewed-vMAJOR.MINOR.PATCH`.

```bash
git switch main && git pull
git tag -a interviewed-v1.0.0 -m "interviewed. 1.0.0"
git push origin interviewed-v1.0.0
gh release create interviewed-v1.0.0 --generate-notes
```

## 6. CD (`.github/workflows/interviewed-deploy.yml`) — выключено

Шаблон: только вручную (`workflow_dispatch`), только при переменной
`DEPLOY_ENABLED=true`, только `main` или `interviewed-v*`, только если для коммита есть
успешный `ci`, одно развёртывание одновременно, окружение `production` с ручным
подтверждением, вызов deploy hook хостинга из секрета, затем ожидание
`/health/ready` до 10 минут. Миграции выполняет хостинг перед переключением
версии (Fly `release_command = "migrate"`), автоматического отката миграций нет.

Если хостинг сам развёртывает из GitHub (Render, Koyeb), оставьте `interviewed-deploy.yml`
выключенным и включите у хостинга «деплой только после успешных проверок»,
чтобы не было двух механизмов. Для Fly.io предпочтителен `interviewed-deploy.yml` с
`flyctl deploy` и токеном с ограниченными правами (OIDC Fly не поддерживает —
проверить на этапе 14).

На этапе 14: выбрать хостинг, создать секрет `DEPLOY_HOOK_URL` (или токен
провайдера), `PRODUCTION_URL`, затем `DEPLOY_ENABLED=true`.

Откат релиза: запустить `deploy` с предыдущим тегом (или Rollback у хостинга);
схема БД остаётся новой — см. `docs/DEPLOYMENT.md`, раздел 8.

## 7. Зависимости и проверки перед коммитом

- `.github/dependabot.yml`: pip, npm (`frontend`), GitHub Actions, Docker;
  еженедельно/ежемесячно, minor и patch группируются, не более 3 PR на экосистему,
  без автослияния. Dependabot обновляет пины в `pyproject.toml`; после такого PR
  пересоберите `constraints.txt` (иначе установка в CI конфликтует):
  ```bash
  .venv/bin/pip install "<пакет>==<версия>" && scripts/update_constraints.sh
  ```
- `.pre-commit-config.yaml`: пробелы, конец файла, YAML/JSON/TOML, конфликты,
  приватные ключи, файлы > 1 МБ, ruff, gitleaks. Секунды, без тестов.
  ```bash
  pip install pre-commit
  pre-commit install -c telegram_interview_app/.pre-commit-config.yaml   # из корня репозитория
  ```
