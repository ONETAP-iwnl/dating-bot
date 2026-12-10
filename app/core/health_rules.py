"""Правила оповещений админу (раздел 11.5 ТЗ). Без зависимостей, чтобы проверять тестами."""

from dataclasses import dataclass

DISK_LIMIT_PERCENT = 80
OUTBOX_STUCK_LIMIT = 20  # готовых к отправке сообщений, которые лежат дольше STUCK_MINUTES
STUCK_MINUTES = 5
FAILED_HOUR_LIMIT = 20  # неудавшихся доставок за час
BACKUP_MAX_AGE_HOURS = 36

ALERT_KEYS = ("disk", "outbox", "failed", "backup")


@dataclass(frozen=True)
class Alert:
    key: str  # один из ALERT_KEYS: по нему не шлём одно и то же чаще раза в 6 часов
    text: str


def evaluate(
    disk_percent: float | None,
    outbox_stuck: int,
    failed_last_hour: int,
    backup_age_hours: float | None,
) -> list[Alert]:
    """Список сработавших оповещений. None означает «не измеряется» (например, нет каталога копий)."""
    alerts: list[Alert] = []
    if disk_percent is not None and disk_percent > DISK_LIMIT_PERCENT:
        alerts.append(
            Alert("disk", f"💾 Диск заполнен на {disk_percent:.0f}% (порог {DISK_LIMIT_PERCENT}%). "
                  "Освободите место или расширьте диск.")
        )
    if outbox_stuck > OUTBOX_STUCK_LIMIT:
        alerts.append(
            Alert(
                "outbox",
                f"📭 Очередь уведомлений не разбирается: {outbox_stuck} сообщений ждут дольше "
                f"{STUCK_MINUTES} минут. Проверьте воркер: docker compose logs worker --tail 30",
            )
        )
    if failed_last_hour > FAILED_HOUR_LIMIT:
        alerts.append(
            Alert(
                "failed",
                f"⚠️ За последний час не доставлено {failed_last_hour} уведомлений "
                f"(порог {FAILED_HOUR_LIMIT}). Причины: docs/DEPLOY.md, раздел 10.",
            )
        )
    if backup_age_hours is not None and backup_age_hours > BACKUP_MAX_AGE_HOURS:
        alerts.append(
            Alert(
                "backup",
                f"🗄 Последней резервной копии базы {backup_age_hours:.0f} ч (порог "
                f"{BACKUP_MAX_AGE_HOURS} ч). Проверьте: docker compose logs backup --tail 30",
            )
        )
    return alerts
