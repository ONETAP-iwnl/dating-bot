#!/bin/sh
# Разовая резервная копия: дамп PostgreSQL и копия каталога с фото.
# Запуск вручную: docker compose run --rm backup sh /scripts/backup.sh
# Переменные: PGHOST, PGUSER, PGPASSWORD, PGDATABASE (задаёт docker-compose.yml),
# BACKUP_DIR (/backups), PHOTO_DIR (/data/photos), BACKUP_KEEP_DAYS (7).
set -eu

BACKUP_DIR=${BACKUP_DIR:-/backups}
PHOTO_DIR=${PHOTO_DIR:-/data/photos}
KEEP_DAYS=${BACKUP_KEEP_DAYS:-7}
stamp=$(date -u +%Y%m%d-%H%M%S)

mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/photos"
# Хвосты прерванных запусков
rm -rf "$BACKUP_DIR"/db/.*.part "$BACKUP_DIR"/photos/*.part

echo "[backup] база данных"
part="$BACKUP_DIR/db/.dating-$stamp.dump.part"
pg_dump -Fc -f "$part"
# Проверка: архив читается и в нём есть таблица users
if ! pg_restore --list "$part" | grep -q "TABLE public users"; then
    echo "[backup] ОШИБКА: дамп не содержит таблицу users, копия отброшена" >&2
    rm -f "$part"
    exit 1
fi
mv "$part" "$BACKUP_DIR/db/dating-$stamp.dump"
find "$BACKUP_DIR/db" -name 'dating-*.dump' -mtime +"$KEEP_DAYS" -delete

echo "[backup] фото"
if [ -d "$PHOTO_DIR" ]; then
    cp -a "$PHOTO_DIR" "$BACKUP_DIR/photos/photos-$stamp.part"
    mv "$BACKUP_DIR/photos/photos-$stamp.part" "$BACKUP_DIR/photos/photos-$stamp"
    # Фото (WebP) почти не сжимаются, поэтому храним только две последние копии
    ls -1d "$BACKUP_DIR"/photos/photos-* | sort -r | tail -n +3 | xargs -r rm -rf
fi

echo "[backup] готово: $stamp"
