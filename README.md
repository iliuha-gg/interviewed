<div align="center">

# interviewed.

**Get ready. Get interviewed.**

A Telegram Mini App for Python Backend interview preparation: lessons, practice
tests and exams with progress stored on the server. Built as a
production-oriented FastAPI + PostgreSQL + React application.

[![CI](https://github.com/iliuha-gg/Illia_Hryb_Projects/actions/workflows/interviewed-ci.yml/badge.svg?branch=main)](https://github.com/iliuha-gg/Illia_Hryb_Projects/actions/workflows/interviewed-ci.yml)
[![License: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-4169E1?logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white)

</div>

## Live Demo

Try the application directly in Telegram:

[🚀 Launch interviewed](https://t.me/interviewed_app?startapp)

Telegram bot: [@interviewed_app](https://t.me/interviewed_app)

> **Status:** pre-release. The learning content and interface are in Russian.

<p align="center">
  <img src="frontend/screenshots/light/home.png" width="200" alt="Home screen">
  <img src="frontend/screenshots/dark/lesson.png" width="200" alt="Lesson reader, dark theme">
  <img src="frontend/screenshots/light/quiz.png" width="200" alt="Practice question">
  <img src="frontend/screenshots/dark/stats.png" width="200" alt="Statistics, dark theme">
</p>

[Features](#features) · [Architecture](#architecture) · [Security](#security) ·
[Testing & CI/CD](#testing--cicd) · [Performance](#performance) ·
[Getting started](#getting-started) · [Deployment](#deployment) ·
[Roadmap](#roadmap) · [License](#license)

## Features

**For learners**

- **A course of 18 subjects.** It has 29 chapters, 147 lessons and 581 concepts.
  Topics include Python, OOP, algorithms, SQL and PostgreSQL, Django, FastAPI,
  async, Docker, CI/CD, architecture and security.
- **An interview bank of 800 questions.** Each question links to the lesson
  fragment that explains it. There are also 60 extra practice tasks.
- **Practice and exam modes.** You choose the number of questions, can skip and
  come back, resume an attempt later and read an explanation for each question.
- **Mistake review.** Wrong answers are collected so you can retry them until
  you get them right.
- **Progress and statistics.** Streaks, accuracy and a per-subject breakdown. The
  reading position syncs across devices.
- **A native Telegram feel.** The app follows the Telegram theme (light, dark or
  system) and supports safe areas, haptics, the back button, deep links and
  reduced motion.

**For the owner and administrators (Gode Mode)**

- **An owner-only control centre.** It has a dashboard, a user list,
  invitations and four access modes: open, invite-only, by request and
  maintenance.
- **Delegated administration.** 43 granular permissions with presets.
  Administrators can be assigned by Telegram ID before they first log in, and
  can be suspended, given an expiry date or revoked instantly.
- **Content Studio.** Edit lessons and questions with versioning and preview.
- **Operations.** Learning analytics, a feedback inbox, feature flags,
  broadcasts through a durable queue, a system health page and an append-only
  audit log.

## Architecture

```mermaid
flowchart LR
    TG["Telegram client<br/>(iOS · Android · Desktop · Web)"] -->|HTTPS| APP
    subgraph APP["Docker container (one process)"]
        direction TB
        SPA["React Mini App<br/>(static, same origin)"]
        API["FastAPI /api/v1"]
        W["Broadcast worker<br/>(background task)"]
    end
    API --> DB[("PostgreSQL")]
    W --> DB
    W -->|Bot API| TGAPI["Telegram Bot API"]
    TGAPI -->|webhook| API
```

- **Modular monolith.** Domain services live in `src/interview_app/modules/*`
  (identity, catalog, learning, quiz, mistakes, analytics, control) and do not
  depend on FastAPI. The HTTP layer in `api/routes/*` is thin.
- **One origin.** The production image serves the built Mini App and the API from
  the same HTTPS host. That means no CORS, one Content Security Policy and one
  unit to deploy.
- **PostgreSQL only.** The app uses SQLAlchemy 2 (async, asyncpg) with 36 tables
  managed by Alembic migrations.
- **Broadcast queue in PostgreSQL, without Redis or Celery.** Deliveries are
  claimed with `FOR UPDATE SKIP LOCKED` under a 5-minute lease, and retries
  respect Telegram's `retry_after`.
- **Content as data.** The course is versioned JSON in `source_materials/`. Each
  import gives the same result and keeps question IDs stable. Past attempts keep
  a snapshot of the question version that was answered.

<details>
<summary><b>Database overview</b></summary>

| Area | Main tables |
|---|---|
| Identity | `users`, `user_sessions` (hashed session tokens, one-time `initData` fingerprints) |
| Catalog | `subjects`, `chapters`, `lessons`, `theory_concepts`, `test_questions`, `test_question_versions`, `test_options`, `source_questions` |
| Learning | `lesson_progress`, `lesson_completions` |
| Quiz | `quiz_attempts`, `quiz_items` (question snapshots; mistakes are derived from them) |
| Control | `control_admins`, `control_admin_grants`, `control_presets`, `control_user_access`, `control_invitations`, `control_feedback`, `control_flags`, `control_broadcasts`, `control_deliveries`, `control_settings`, `control_audit` (immutable, enforced by a trigger) |

The full design is in [`ARCHITECTURE.md`](ARCHITECTURE.md) (in Russian).
</details>

## Security

- **Telegram authentication.** The server verifies `initData` with HMAC-SHA-256
  using the bot token. It expires quickly and cannot be replayed. The API then
  issues its own session token, which the server stores only as a hash. A Telegram ID sent by the client is never
  trusted.
- **Permissions checked on every request.** The owner is identified only from
  server configuration. Roles and permissions are read from PostgreSQL on each
  request, so revocation takes effect immediately. Administrators cannot demote
  or edit the owner.
- **User isolation.** Every query for personal data is scoped to the
  authenticated user.
- **Request hardening.** Trusted hosts, request-size and rate limits, a Content
  Security Policy that only allows Telegram Web to frame the app, and safe error
  responses.
- **Logging.** Structured logs never contain tokens, `initData` or personal data.
- **Fail-closed production config.** The app refuses to start in production with
  debug mode, development login or placeholder credentials.
- **Supply chain.** Dependencies are pinned in `constraints.txt` and GitHub
  Actions are pinned to commit SHAs. Dependabot, `pip-audit`, `npm audit`,
  Trivy, CodeQL and Gitleaks run in CI or pre-commit.
- **Container.** Non-root user, read-only application files, and no pip or
  compilers in the runtime image.

Details are in [`docs/SECURITY.md`](docs/SECURITY.md). The project has not been
independently penetration-tested.

## Testing & CI/CD

| Layer | Tooling |
|---|---|
| Backend | pytest (unit and integration tests on real PostgreSQL), Ruff |
| Content | `validate.py --release`: coverage of all 800 questions, links and structure |
| Database | `alembic upgrade head` and `alembic check` (models and migrations stay in sync) |
| Frontend | ESLint, TypeScript, Vitest, production build |
| End-to-end | Playwright on Chromium and WebKit, against an isolated test server with a fake Telegram SDK |
| Container | Image build, migrations, import, health and header smoke tests, graceful shutdown, Trivy |

The [CI workflow](../.github/workflows/interviewed-ci.yml) runs these checks on
pushes to main and pull requests that touch this project or its workflow,
with read-only permissions and no secrets. Deployment is a separate
workflow: it is started manually, needs an approval and only deploys commits that
passed CI. Details are in [`docs/CI_CD.md`](docs/CI_CD.md).

## Performance

These are **local benchmark results, not a production guarantee**. The test ran
one uvicorn process in the production Docker image, with PostgreSQL 18 in a
container, on a developer laptop. Each virtual user ran a mixed scenario in a
loop with no pauses (login, catalog, lessons, quiz answers, statistics) for
30 seconds per level.

| Virtual users | Requests/s | Median latency | p95 latency | Errors |
|---:|---:|---:|---:|---:|
| 10 | 432 | 21 ms | 43 ms | 0 % |
| 50 | 428 | 95 ms | 257 ms | 0 % |
| 100 | 419 | 190 ms | 535 ms | 0 % |

Throughput was limited by the CPU of the single process at about 430 requests
per second, and the process used about 110 MB of RAM. A real user sends a request
every few seconds, so 100 real users generate far less load than 100 virtual
users with no pauses. Methodology and limitations are in
[`docs/PERFORMANCE.md`](docs/PERFORMANCE.md).

## Getting started

Use Python 3.14, Node.js 24 and Docker Compose. For a native PostgreSQL 17+
installation, see [local development](docs/DEVELOPMENT.md).

```bash
git clone https://github.com/iliuha-gg/Illia_Hryb_Projects.git && cd Illia_Hryb_Projects/telegram_interview_app
cp -n .env.example .env                    # local settings, never committed
docker compose up -d --wait postgres       # local PostgreSQL

python3.14 -m venv .venv
.venv/bin/pip install -c constraints.txt ".[dev]"
.venv/bin/alembic upgrade head
.venv/bin/interview-import-content         # imports the course; safe to rerun
.venv/bin/uvicorn interview_app.main:app --app-dir src --port 8178 --reload
```

For local browser sign-in, set `APP_DEV_AUTH=true` in your development
`.env` only. Start the frontend in a second terminal from
`telegram_interview_app`. Vite proxies API requests to port 8178.

```bash
cd frontend && npm ci && npm run dev       # http://127.0.0.1:5173
```

Run the checks from `telegram_interview_app`. The integration suite resets
the schema in the disposable test database.

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
docker compose --profile test up -d --wait postgres-test
APP_DEV_AUTH=false TEST_DATABASE_URL=postgresql+asyncpg://interview_test:change_me_test@127.0.0.1:54330/interview_app_test \
  .venv/bin/pytest
(cd source_materials/source_materials && ../../.venv/bin/python validate.py --release)
cd frontend && npm run lint && npm run typecheck && npm test
```

Backend settings use the `APP_` prefix and are documented in
[`.env.example`](.env.example). The local development guide is
[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) (in Russian); it also explains how
to start the isolated test server that the Playwright tests (`npm run test:e2e`)
need.

### Run the production image locally

```bash
cp -n deploy/prod.env.example .env.production   # fill in locally
docker compose -f compose.prod.yml --env-file .env.production build app
docker compose -f compose.prod.yml --env-file .env.production up -d db
docker compose -f compose.prod.yml --env-file .env.production run --rm migrate
docker compose -f compose.prod.yml --env-file .env.production run --rm import
docker compose -f compose.prod.yml --env-file .env.production up -d app
curl http://127.0.0.1:8080/health/ready
```

## Deployment

Production is one container plus PostgreSQL. Migrations run as a release step
before the new version receives traffic. Content import is a separate step that
you run explicitly; deployments never run it. There are two health endpoints:

- `/health/live` reports that the process is running and which version it is.
- `/health/ready` reports that the database is reachable and its schema is up to
  date.

The guides are in Russian:

- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md): hosting, backups, rollback and
  operations.
- [`docs/TELEGRAM.md`](docs/TELEGRAM.md): bot setup.
- [`docs/PRODUCTION_CHECKLIST.md`](docs/PRODUCTION_CHECKLIST.md): launch checklist.

## Project structure

```
src/interview_app/   FastAPI app: core/, db/, modules/ (domain), api/routes/ (HTTP)
alembic/             database migrations
frontend/            React + TypeScript Mini App, Vitest and Playwright tests
source_materials/    course content (JSON) and its validator
tests/               pytest unit and PostgreSQL integration tests
scripts/             content pipeline, Telegram setup, backups, load test
docker/ deploy/      container entrypoint and production env template
docs/                security, performance, deployment, Telegram and admin guides
```

## Roadmap

- [x] Course content: all 800 questions covered
- [x] Telegram authentication, progress, quizzes, statistics and mistake review
- [x] Owner control centre and delegated administration
- [x] Production container, CI and backups
- [ ] First production deployment and testing on real devices
- [ ] v1.0.0 release
- [ ] English interface

## Contributing

Issues and pull requests are welcome. Work on a branch, keep the checks above
passing, and describe what you changed and how you verified it. Report security
issues privately as described in [`SECURITY.md`](SECURITY.md), not in public
issues.

## License

- **Source code** is licensed under [MIT](LICENSE).
- **Educational content** in `source_materials/` (questions, lessons and tests)
  is **not** covered by the MIT license. See
  [`source_materials/NOTICE.md`](source_materials/NOTICE.md).
