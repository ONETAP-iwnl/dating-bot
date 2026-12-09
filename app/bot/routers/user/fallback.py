"""Подключается последним: ловит нажатия кнопок, которые никто не обработал
(устаревшие сообщения, кнопки после перезапуска, состояние уже сменилось)."""

from aiogram import Router
from aiogram.types import CallbackQuery

from app.bot import texts

router = Router(name="fallback")


@router.callback_query()
async def stale_button(callback: CallbackQuery) -> None:
    await callback.answer(texts.STALE_BUTTON)
