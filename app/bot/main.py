"""Точка входа бота: python -m app.bot.main

Режимы:
- WEBHOOK_URL пуст — long polling (для разработки);
- WEBHOOK_URL задан — webhook за nginx (для продакшена).
В обоих режимах поднимается HTTP-сервер с /health (для healthcheck в Docker).
"""

import asyncio
import signal

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import ErrorEvent
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import DefaultKeyBuilder, RedisStorage
from aiogram.webhook.aiohttp_server import SimpleRequestHandler
from aiohttp import web
from redis.asyncio import Redis
from sqlalchemy import text

from app.bot import monitor
from app.bot.middlewares.context import ContextMiddleware
from app.bot.middlewares.throttle import ThrottleMiddleware
from app.bot.routers import admin, moderator
from app.bot.routers.user import commands as user_commands
from app.bot.routers.user import complaints as user_complaints
from app.bot.routers.user import feed as user_feed
from app.bot.routers.user import messages as user_messages
from app.bot.routers.user import fallback as user_fallback
from app.bot.routers.user import menu as user_menu
from app.bot.routers.user import profile as user_profile
from app.bot.routers.user import support as user_support
from app.bot.routers.user import registration as user_registration
from app.core.config import Config, get_config
from app.core.db import make_engine, make_session_factory
from app.core.logging import get_logger, setup_logging
from app.services import users as users_service
from app.services.settings import SettingsService
from app.storage.local import LocalDisk

WEBHOOK_PATH = "/webhook"
log = get_logger("bot")


def build_dispatcher(config: Config, redis: Redis, session_factory, settings: SettingsService):
    # FSM-состояния живут в Redis 24 часа (раздел 12.3 ТЗ)
    storage = RedisStorage.from_url(
        config.redis_url,
        key_builder=DefaultKeyBuilder(with_destiny=True),
        state_ttl=86400,
        data_ttl=86400,
    )
    dp = Dispatcher(storage=storage)
    # Эти объекты хендлеры получают по имени параметра (redis, photo_storage)
    dp["redis"] = redis
    dp["photo_storage"] = LocalDisk(config.photo_dir)
    dp["photo_dir"] = config.photo_dir
    dp["openai_api_key"] = config.openai_api_key
    dp["photo_moderation_enabled"] = config.photo_moderation_enabled
    dp["settings_service"] = settings

    # Порядок: throttle -> context -> хендлеры (раздел 10.3 ТЗ)
    throttle = ThrottleMiddleware(redis)
    context = ContextMiddleware(session_factory, redis, settings)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(throttle)
        observer.outer_middleware(context)

    # Порядок важен: побеждает первый подходящий хендлер.
    # 1. кнопки меню и команды сбрасывают любой диалог и работают в любом состоянии;
    # 2. роутеры модератора и админа закрыты фильтром роли (для остальных пропускают дальше);
    # 3. регистрация и правка анкеты ловят ответы по состоянию FSM;
    # 4. fallback ловит устаревшие кнопки и должен стоять последним.
    dp.include_router(user_menu.router)
    dp.include_router(user_commands.router)
    dp.include_router(user_support.router)
    dp.include_router(moderator.router)
    dp.include_router(admin.router)
    dp.include_router(user_registration.router)
    dp.include_router(user_profile.router)
    dp.include_router(user_messages.router)
    dp.include_router(user_complaints.router)
    dp.include_router(user_feed.router)
    dp.include_router(user_fallback.router)

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        """Устаревшие кнопки не ошибка бота: логируем тихо. Остальное пишем с трассировкой."""
        exc = event.exception
        if isinstance(exc, TelegramBadRequest) and (
            "query is too old" in str(exc) or "query ID is invalid" in str(exc)
        ):
            log.info("stale_callback_ignored")
            return True
        log.error("update_failed", exc_info=exc)
        return True

    return dp


def build_web_app(bot: Bot, dp: Dispatcher, config: Config, engine, redis: Redis) -> web.Application:
    app = web.Application()

    async def health(_: web.Request) -> web.Response:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            await redis.ping()
        except Exception:
            log.exception("healthcheck_failed")
            return web.json_response({"status": "error"}, status=503)
        return web.json_response({"status": "ok"})

    app.router.add_get("/health", health)

    if config.use_webhook:
        SimpleRequestHandler(
            dispatcher=dp, bot=bot, secret_token=config.webhook_secret
        ).register(app, path=WEBHOOK_PATH)
    return app


async def main() -> None:
    config = get_config()
    setup_logging(config.log_level)

    if config.use_webhook and not config.webhook_secret:
        raise SystemExit("WEBHOOK_SECRET обязателен, если задан WEBHOOK_URL")

    engine = make_engine(config.database_url)
    session_factory = make_session_factory(engine)
    redis = Redis.from_url(config.redis_url, decode_responses=True)
    settings = SettingsService(session_factory, redis)

    # Первичная инициализация: настройки по умолчанию и админы из ADMIN_IDS
    await settings.ensure_defaults()
    async with session_factory() as session:
        await users_service.bootstrap_admins(session, redis, config.admin_ids)

    bot = Bot(config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(config, redis, session_factory, settings)

    web_app = build_web_app(bot, dp, config, engine, redis)
    runner = web.AppRunner(web_app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.app_port).start()
    log.info("http_started", port=config.app_port, webhook=config.use_webhook)

    monitor_task = asyncio.create_task(
        monitor.run(bot, session_factory, redis, config.photo_dir), name="monitor"
    )
    try:
        if config.use_webhook:
            await bot.set_webhook(
                config.webhook_url,
                secret_token=config.webhook_secret,
                allowed_updates=dp.resolve_used_update_types(),
                drop_pending_updates=False,
            )
            stop = asyncio.Event()
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, stop.set)
            log.info("webhook_set", url=config.webhook_url)
            await stop.wait()
        else:
            # В режиме polling webhook должен быть снят, иначе Telegram не отдаст апдейты
            await bot.delete_webhook(drop_pending_updates=False)
            log.info("polling_started")
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        log.info("shutting_down")
        monitor_task.cancel()
        await runner.cleanup()
        await dp.storage.close()
        await bot.session.close()
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
