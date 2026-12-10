"""Измерения для оповещений: диск, очередь уведомлений, ошибки доставки, свежесть копий."""

import asyncio
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.health_rules import STUCK_MINUTES, Alert, evaluate
from app.models import Outbox


def disk_percent(path: str) -> float | None:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return 100 * usage.used / usage.total if usage.total else None


def backup_age_hours(backup_dir: str) -> float | None:
    """Возраст свежайшего дампа базы. None, если каталога копий нет или он пуст."""
    dumps = list(Path(backup_dir, "db").glob("dating-*.dump"))
    if not dumps:
        return None
    newest = max(path.stat().st_mtime for path in dumps)
    return (time.time() - newest) / 3600


async def current_alerts(session: AsyncSession, photo_dir: str, backup_dir: str) -> list[Alert]:
    now = datetime.now(UTC)
    stuck = await session.scalar(
        select(func.count())
        .select_from(Outbox)
        .where(
            Outbox.status == "pending",
            Outbox.send_after < now - timedelta(minutes=STUCK_MINUTES),
        )
    )
    failed = await session.scalar(
        select(func.count())
        .select_from(Outbox)
        .where(Outbox.status == "failed", Outbox.created_at > now - timedelta(hours=1))
    )
    disk, backup = await asyncio.gather(
        asyncio.to_thread(disk_percent, photo_dir),
        asyncio.to_thread(backup_age_hours, backup_dir),
    )
    return evaluate(disk, int(stuck or 0), int(failed or 0), backup)
