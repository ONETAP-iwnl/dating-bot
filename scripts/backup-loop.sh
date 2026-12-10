#!/bin/sh
# Запускает backup.sh раз в сутки в BACKUP_HOUR_UTC (по умолчанию 03:00 UTC).
set -eu

hour=${BACKUP_HOUR_UTC:-3}
hour=$(echo "$hour" | sed 's/^0*//')   # «03» в арифметике shell считалось бы восьмеричным
hour=${hour:-0}
echo "[backup] копия каждый день в ${hour}:00 UTC"

while true; do
    now=$(date -u +%s)
    wait=$(( (hour * 3600 - now % 86400 + 86400) % 86400 ))
    sleep "$wait"
    sh /scripts/backup.sh || echo "[backup] ОШИБКА, следующая попытка через сутки" >&2
    sleep 61   # чтобы не запуститься второй раз в ту же минуту
done
