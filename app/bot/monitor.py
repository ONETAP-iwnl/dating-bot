"""Фоновая проверка состояния: раз в 5 минут шлёт админам оповещения (раздел 11.5 ТЗ).

Работает в процессе бота, а не воркера: если воркер умер, оповестить об этом должен кто-то другой.
Одно и то же оповещение повторяется не чаще раза в 6 часов; когда проблема ушла, счётчик сбрасывается.
"""

import asyncio

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.health_rules import ALERT_KEYS
from app.core.logging import get_logger
from app.core.roles import Role
from app.models import User
from app.services import health as health_service

log = get_logger("monitor")

INTERVAL_SECONDS = 300
FIRST_DELAY_SECONDS = 90  # даём всем сервисам подняться после запуска
REPEAT_SECONDS = 6 * 3600


async def check_once(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    redis: Redis,
    photo_dir: str,
    backup_dir: str,
) -> int:
    """Одна проверка. Возвращает число отправленных оповещений."""
    async with session_factory() as session:
        alerts = await health_service.current_alerts(session, photo_dir, backup_dir)
        admin_ids = list(
            (await session.scalars(select(User.id).where(User.role == Role.ADMIN.value))).all()
        )

    active = {alert.key for alert in alerts}
    for key in ALERT_KEYS:
        if key not in active:
            await redis.delete(f"alert:{key}")  # проблема ушла: при повторе оповестим снова

    sent = 0
    for alert in alerts:
        # NX: оповещение уже отправлялось в последние 6 часов
        if not await redis.set(f"alert:{alert.key}", "1", nx=True, ex=REPEAT_SECONDS):
            continue
        log.warning("alert", key=alert.key)
        for admin_id in admin_ids:
            try:
                await bot.send_message(admin_id, alert.text)
                sent += 1
            except TelegramAPIError:
                pass  # админ мог остановить бота
    return sent


async def run(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    redis: Redis,
    photo_dir: str,
    backup_dir: str = "/backups",
) -> None:
    await asyncio.sleep(FIRST_DELAY_SECONDS)
    while True:
        try:
            await check_once(bot, session_factory, redis, photo_dir, backup_dir)
        except Exception:
            log.exception("monitor_failed")
        await asyncio.sleep(INTERVAL_SECONDS)
