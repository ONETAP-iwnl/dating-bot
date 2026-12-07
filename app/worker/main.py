"""Воркер фоновых задач (arq): python -m arq app.worker.main.WorkerSettings

Сейчас — каркас. Задачи появятся по этапам (раздел 13 ТЗ):
- этап 1: обработка и сжатие фото, уборка файлов;
- этап 2: отправка уведомлений из outbox, дайджесты входящих оценок;
- этап 4: ночной срез статистики в daily_stats.
"""

from arq.connections import RedisSettings

from app.core.config import get_config
from app.core.db import make_engine, make_session_factory
from app.core.logging import get_logger, setup_logging

log = get_logger("worker")


async def ping(ctx) -> str:
    """Проверочная задача, чтобы убедиться, что воркер жив и очередь работает."""
    return "pong"


async def startup(ctx) -> None:
    config = get_config()
    setup_logging(config.log_level)
    engine = make_engine(config.database_url)
    ctx["engine"] = engine
    ctx["session_factory"] = make_session_factory(engine)
    log.info("worker_started")


async def shutdown(ctx) -> None:
    await ctx["engine"].dispose()
    log.info("worker_stopped")


class WorkerSettings:
    functions = [ping]
    cron_jobs: list = []
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_config().redis_url)
