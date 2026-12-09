"""Воркер фоновых задач (arq): python -m arq app.worker.main.WorkerSettings

Сейчас — каркас. Задачи появятся по этапам (раздел 13 ТЗ):
- этап 1: уборка файлов удалённых фото (готово);
- этап 2: отправка уведомлений из outbox, дайджесты входящих оценок;
- этап 4: ночной срез статистики в daily_stats.
"""

from arq import cron
from arq.connections import RedisSettings

from app.core.config import get_config
from app.core.db import make_engine, make_session_factory
from app.core.logging import get_logger, setup_logging
from app.services import photos as photos_service
from app.storage.local import LocalDisk

log = get_logger("worker")


async def ping(ctx) -> str:
    """Проверочная задача, чтобы убедиться, что воркер жив и очередь работает."""
    return "pong"


async def cleanup_photos(ctx) -> int:
    """Раз в сутки стирает файлы фото, которые пользователи удалили больше суток назад."""
    removed = await photos_service.purge_deleted(ctx["session_factory"], ctx["storage"])
    log.info("photos_purged", removed=removed)
    return removed


async def startup(ctx) -> None:
    config = get_config()
    setup_logging(config.log_level)
    engine = make_engine(config.database_url)
    ctx["engine"] = engine
    ctx["session_factory"] = make_session_factory(engine)
    ctx["storage"] = LocalDisk(config.photo_dir)
    log.info("worker_started")


async def shutdown(ctx) -> None:
    await ctx["engine"].dispose()
    log.info("worker_stopped")


class WorkerSettings:
    functions = [ping, cleanup_photos]
    cron_jobs = [cron(cleanup_photos, hour=4, minute=0)]  # 04:00 UTC
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_config().redis_url)
