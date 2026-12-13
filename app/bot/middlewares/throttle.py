from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message, TelegramObject
from redis.asyncio import Redis

THROTTLE_MS = 500


class ThrottleMiddleware(BaseMiddleware):
    """Одно действие в полсекунды на пользователя (раздел 11.3 ТЗ).

    Лишние апдейты молча отбрасываются. На нажатие кнопки отвечаем пустым
    answer, чтобы у кнопки не крутились «часики».
    """

    def __init__(self, redis: Redis):
        self.redis = redis

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)
        # Фото из альбома приходят пачкой в один момент. Их защищают суточный лимит
        # загрузок и блокировка на пользователя (photo_intake), а не этот лимит.
        if isinstance(event, Message) and event.photo:
            return await handler(event, data)
        allowed = await self.redis.set(f"throttle:{user.id}", 1, nx=True, px=THROTTLE_MS)
        if not allowed:
            if isinstance(event, CallbackQuery):
                try:
                    await event.answer()
                except TelegramBadRequest:
                    pass  # «query is too old»: кнопке уже нечего показывать
            return None
        return await handler(event, data)
