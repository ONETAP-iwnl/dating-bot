"""Кнопки главного меню. Подключается первым: нажатие кнопки сбрасывает любой диалог."""

from typing import Any

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import feed_flow, texts
from app.bot.views import show_my_profile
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


@router.message(F.text == texts.BTN_VIEW)
async def btn_view(
    message: Message,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    await feed_flow.start_feed(bot, session, redis, photo_storage, message.from_user.id, app_settings)


@router.message(F.text == texts.BTN_INCOMING)
async def btn_incoming(
    message: Message,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    await feed_flow.start_incoming(bot, session, redis, photo_storage, message.from_user.id, app_settings)


@router.message(F.text == texts.BTN_MATCHES)
async def btn_matches(message: Message, state: FSMContext, bot: Bot, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    await state.clear()
    await feed_flow.show_matches(bot, session, message.from_user.id)


@router.callback_query(F.data == "noop")
async def noop(callback: CallbackQuery) -> None:
    await callback.answer()
