"""Кнопки главного меню. Подключается первым: нажатие кнопки сбрасывает любой диалог."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import texts
from app.bot.views import show_my_profile
from app.services import profiles as profiles_service
from app.storage.base import PhotoStorage

router = Router(name="user_menu")


@router.message(F.text == texts.BTN_PROFILE)
async def btn_profile(
    message: Message,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    await show_my_profile(bot, message.from_user.id, message.from_user.id, session, redis, photo_storage)


@router.message(F.text.in_({texts.BTN_VIEW, texts.BTN_INCOMING, texts.BTN_MATCHES}))
async def btn_not_ready_yet(message: Message, state: FSMContext, session: AsyncSession) -> None:
    """Заглушка: лента, входящие оценки и матчи появятся на этапе 2."""
    if message.from_user is None:
        return
    await state.clear()
    profile = await profiles_service.get_profile(session, message.from_user.id)
    if not profiles_service.is_ready(profile):
        await message.answer(texts.NEED_PROFILE)
        return
    await message.answer(texts.STAGE_STUB)


@router.callback_query(F.data == "noop")
async def noop(callback: CallbackQuery) -> None:
    await callback.answer()
