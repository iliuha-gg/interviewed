# syntax=docker/dockerfile:1.7
# interviewed. — один образ: API FastAPI + собранный Mini App (один origin).
# Секретов в образе нет: всё через переменные окружения при запуске.

# --- 1. Сборка frontend ---
FROM node:25-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- 2. Python-зависимости в отдельном окружении ---
FROM python:3.14-alpine AS backend
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
RUN python -m venv /opt/venv
COPY pyproject.toml constraints.txt ./
COPY src ./src
RUN /opt/venv/bin/pip install -c constraints.txt . \
    && /opt/venv/bin/pip uninstall -y pip

# --- 3. Минимальный runtime без компиляторов и исходников frontend ---
FROM python:3.14-alpine AS runtime
ARG APP_VERSION=dev
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    APP_VERSION=${APP_VERSION} \
    APP_LOG_FORMAT=json \
    APP_STATIC_DIR=/app/static \
    APP_CONTENT_ROOT=/app/source_materials/source_materials \
    PORT=8000
# pip и ensurepip в runtime не нужны: меньше пакетов — меньше уязвимостей.
# Для аналитики нужны часовые пояса IANA. Обновляем пакеты базового образа.
RUN apk --no-cache upgrade \
    && apk --no-cache add tzdata \
    # Приложение работает только с PostgreSQL. Оставляем остальные зависимости CPython.
    && apk add --no-cache --virtual .app-rundeps \
        $(apk info --depends .python-rundeps | grep '^so:' | grep -v '^so:libsqlite3\.') \
    && apk del .python-rundeps \
    && rm -rf /usr/local/lib/python3.14/sqlite3 /usr/local/lib/python3.14/lib-dynload/_sqlite3*.so \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.14/ensurepip \
    && addgroup -S -g 10001 app \
    && adduser -S -D -H -u 10001 -G app -h /app -s /sbin/nologin app
WORKDIR /app
COPY --from=backend /opt/venv /opt/venv
COPY alembic.ini ./
COPY alembic ./alembic
COPY source_materials/source_materials ./source_materials/source_materials
COPY scripts/telegram_setup.py scripts/audit_retention.py ./scripts/
COPY docker/entrypoint.sh /usr/local/bin/entrypoint
COPY --from=frontend /src/frontend/dist ./static
RUN chmod 0555 /usr/local/bin/entrypoint && chown -R root:root /app && chmod -R a+rX,a-w /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health/live',timeout=4)"]
STOPSIGNAL SIGTERM
ENTRYPOINT ["entrypoint"]
CMD ["serve"]
