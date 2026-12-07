from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.roles import Role
from app.services import users as users_service
from app.services.settings import SettingsService


class ContextMiddleware(BaseMiddleware):
    """Для каждого апдейта: создаёт или обновляет пользователя, кладёт в data
    `session` (сессия БД), `user_role` и `app_settings` (словарь настроек).

    Порядок middleware (раздел 10.3 ТЗ): throttle -> context -> хендлеры.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis: Redis,
        settings: SettingsService,
    ):
        self.session_factory = session_factory
        self.redis = redis
        self.settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        async with self.session_factory() as session:
            data["session"] = session
            data["app_settings"] = await self.settings.get_all()
            if user is None or user.is_bot:
                data["user_role"] = Role.USER.value
            else:
                await users_service.touch_user(session, user.id, user.username)
                data["user_role"] = await users_service.get_role(session, self.redis, user.id)
            return await handler(event, data)
