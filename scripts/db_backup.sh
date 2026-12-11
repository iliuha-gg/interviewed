#!/bin/sh
# Резервная копия PostgreSQL в формате custom (pg_dump -Fc) с контрольной суммой.
# Использование: DATABASE_URL='postgresql://user:pass@host:5432/db' scripts/db_backup.sh [каталог]
# URL берите без "+asyncpg". Пароль не печатается. Каталог по умолчанию — backups/ (в .gitignore).
set -eu
if command -v sha256sum > /dev/null; then SHA=sha256sum; else SHA="shasum -a 256"; fi
: "${DATABASE_URL:?Задайте DATABASE_URL (postgresql://...)}"
dir="${1:-backups}"
umask 077
mkdir -p "$dir"
file="$dir/interviewed_$(date -u +%Y%m%dT%H%M%SZ).dump"
pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$file"
pg_restore --list "$file" > /dev/null   # файл читается целиком
(cd "$dir" && $SHA "$(basename "$file")") > "$file.sha256"
echo "OK: $file ($(wc -c < "$file") байт)"
