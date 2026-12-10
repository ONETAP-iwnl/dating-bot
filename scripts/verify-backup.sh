#!/bin/sh
# Проверяет, что свежая копия восстанавливается: разворачивает её во временную базу,
# считает строки в основных таблицах и удаляет временную базу.
# Запуск: docker compose run --rm backup sh /scripts/verify-backup.sh
set -eu

BACKUP_DIR=${BACKUP_DIR:-/backups}
latest=$(ls -1 "$BACKUP_DIR"/db/dating-*.dump 2>/dev/null | sort | tail -n 1 || true)
if [ -z "$latest" ]; then
    echo "Копий нет. Сначала: docker compose run --rm backup sh /scripts/backup.sh" >&2
    exit 1
fi
echo "Проверяю: $latest"

dropdb --if-exists restore_check
createdb restore_check
trap 'dropdb --if-exists restore_check' EXIT
pg_restore -d restore_check --no-owner "$latest"
for table in users profiles photos interactions matches complaints; do
    count=$(psql -d restore_check -tAc "SELECT count(*) FROM $table")
    echo "  $table: $count"
done
echo "Копия восстанавливается."
