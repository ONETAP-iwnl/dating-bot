"""Воркер фоновых задач (arq): python -m arq app.worker.main.WorkerSettings

Сейчас — каркас. Задачи появятся по этапам (раздел 13 ТЗ):
- этап 1: уборка файлов удалённых фото (готово);
- этап 2: отправка уведомлений из outbox, дайджесты входящих оценок (готово);
- этап 4: ночной срез статистики в daily_stats (готово).
"""

import logging
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from arq import cron
from arq.connections import RedisSettings
from redis.asyncio import Redis

from app.core.config import get_config
from app.core.db import make_engine, make_session_factory
from app.core.logging import get_logger, setup_logging
from app.services import feed as feed_service
from app.services import photos as photos_service
from app.services import stats as stats_service
from app.services.settings import SettingsService
from app.storage.local import LocalDisk
from app.worker.delivery import cleanup_outbox, process_outbox

log = get_logger("worker")


async def ping(ctx) -> str:
    """Проверочная задача, чтобы убедиться, что воркер жив и очередь работает."""
    return "pong"


async def cleanup_photos(ctx) -> int:
    """Раз в сутки стирает файлы фото, которые пользователи удалили больше суток назад."""
    removed = await photos_service.purge_deleted(ctx["session_factory"], ctx["storage"])
    log.info("photos_purged", removed=removed)
    return removed


async def snapshot_stats(ctx) -> dict:
    """Ночью записывает показатели за вчерашние сутки (UTC) в daily_stats."""
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    async with ctx["session_factory"]() as session:
        metrics = await stats_service.snapshot_day(session, yesterday)
    log.info("stats_snapshot", day=str(yesterday), **metrics)
    return metrics


async def reset_feeds(ctx) -> int:
    """Раз в минуту: откат ленты тем, у кого прошло FEED_RESET_HOURS часов после её конца."""
    settings = await ctx["settings"].get_all()
    async with ctx["session_factory"]() as session:
        user_ids = await feed_service.reset_due_feeds(session, ctx["cache"], settings)
    if user_ids:
        log.info("feeds_reset", count=len(user_ids))
    return len(user_ids)


async def startup(ctx) -> None:
    config = get_config()
    setup_logging(config.log_level)
    # arq пишет две строки на каждый запуск cron-задачи, а outbox разбирается каждую секунду
    logging.getLogger("arq.worker").setLevel(logging.WARNING)
    engine = make_engine(config.database_url)
    ctx["engine"] = engine
    ctx["session_factory"] = make_session_factory(engine)
    ctx["storage"] = LocalDisk(config.photo_dir)
    # ctx["redis"] занят самим arq, поэтому для кэша и блокировок отдельное подключение
    ctx["cache"] = Redis.from_url(config.redis_url, decode_responses=True)
    ctx["settings"] = SettingsService(ctx["session_factory"], ctx["cache"])
    ctx["bot"] = Bot(config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    log.info("worker_started")


async def shutdown(ctx) -> None:
    await ctx["bot"].session.close()
    await ctx["cache"].aclose()
    await ctx["engine"].dispose()
    log.info("worker_stopped")


class WorkerSettings:
    functions = [ping, cleanup_photos, process_outbox, cleanup_outbox, snapshot_stats, reset_feeds]
    cron_jobs = [
        cron(process_outbox, second=set(range(60)), run_at_startup=True, timeout=55),
        cron(reset_feeds, second=0, run_at_startup=True, timeout=55),  # каждую минуту
        cron(cleanup_photos, hour=4, minute=0),  # 04:00 UTC
        cron(cleanup_outbox, hour=4, minute=10),
        cron(snapshot_stats, hour=0, minute=10),  # 00:10 UTC, срез за вчера
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_config().redis_url)
