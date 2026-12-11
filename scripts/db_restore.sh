#!/bin/sh
# Восстановление дампа в ПУСТУЮ базу. Существующие данные не перезаписываются:
# если в целевой базе есть таблицы, скрипт останавливается.
# Использование: TARGET_URL='postgresql://user:pass@host:5432/new_db' scripts/db_restore.sh файл.dump
set -eu
if command -v sha256sum > /dev/null; then SHA=sha256sum; else SHA="shasum -a 256"; fi
: "${TARGET_URL:?Задайте TARGET_URL пустой базы (postgresql://...)}"
file="${1:?Укажите файл дампа}"
if [ -f "$file.sha256" ]; then (cd "$(dirname "$file")" && $SHA -c "$(basename "$file").sha256" > /dev/null); fi
tables=$(psql "$TARGET_URL" -Atc "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
if [ "$tables" != "0" ]; then
  echo "Отказ: в целевой базе уже $tables таблиц. Восстанавливайте в новую пустую базу." >&2
  exit 1
fi
pg_restore --no-owner --no-privileges --exit-on-error --single-transaction \
  --dbname="$TARGET_URL" "$file"
psql "$TARGET_URL" -Atc "SELECT 'alembic ' || version_num FROM alembic_version"
echo "OK: восстановлено"
