"""Статистика (раздел 7.2 ТЗ): сутки, 7 дней, 30 дней, всё время. Кэш в Redis на 5 минут."""

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.core.stats_format import format_stats
from app.services import stats as stats_service

router = Router(name="admin_stats")


@router.callback_query(F.data.regexp(r"^ad:s[tr]:[dwma]$"))
async def on_stats(
    callback: CallbackQuery, session: AsyncSession, redis: Redis, photo_dir: str
) -> None:
    _, action, period = (callback.data or "").split(":")
    if not isinstance(callback.message, Message):
        await callback.answer(texts.STALE_BUTTON)
        return
    # «Обновить» (sr) пропускает кэш, переключение периода (st) берёт его
    data = await stats_service.collect(session, redis, period, photo_dir, use_cache=action == "st")
    await callback.answer()
    try:
        await callback.message.edit_text(format_stats(data), reply_markup=keyboards.stats_kb(period))
    except TelegramBadRequest:
        pass  # те же данные: сообщение не изменилось
