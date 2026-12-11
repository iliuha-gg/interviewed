#!/bin/sh
# Команды контейнера: serve (по умолчанию), migrate, import-content.
# Миграции не запускаются неявно, кроме APP_MIGRATE_ON_START=true (для хостингов
# без отдельного шага выпуска). Откат миграций автоматически не выполняется.
set -eu

case "${1:-serve}" in
  migrate)
    exec alembic upgrade head
    ;;
  import-content)
    # Идемпотентно; правки редакции защищены проверкой конфликтов.
    exec interview-import-content
    ;;
  serve)
    if [ "${APP_MIGRATE_ON_START:-false}" = "true" ]; then
      alembic upgrade head
    fi
    # Заголовки X-Forwarded-* принимаются только от адресов FORWARDED_ALLOW_IPS
    # (по умолчанию 127.0.0.1). Укажите адрес/подсеть прокси хостинга.
    exec uvicorn interview_app.main:app \
      --host 0.0.0.0 --port "${PORT:-8000}" \
      --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}" \
      --no-access-log --timeout-graceful-shutdown 20 \
      --workers 1
    ;;
  *)
    exec "$@"
    ;;
esac
