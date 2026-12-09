"""Команды пользователя. Роутер подключается раньше регистрации и правки анкеты,
чтобы команды работали в любом состоянии диалога и не принимались за текст ответа."""

from aiogram import Bot, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.bot.photo_intake import replace_flag_key
from app.bot.routers.user.profile import ask_delete
from app.bot.routers.user.registration import begin_registration
from app.bot.views import show_my_profile
from app.services import profiles as profiles_service
from app.storage.base import PhotoStorage

router = Router(name="user_commands")


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict,
    user_role: str,
) -> None:
    if message.from_user is None:
        return
    user_id = message.from_user.id
    await state.clear()
    profile = await profiles_service.get_profile(session, user_id)
    if profiles_service.is_ready(profile):
        await message.answer(texts.WELCOME_BACK, reply_markup=keyboards.main_menu(user_role))
        return
    await begin_registration(bot, user_id, state, session, redis, photo_storage, app_settings)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(texts.HELP)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, redis: Redis) -> None:
    await state.clear()
    if message.from_user is not None:
        await redis.delete(replace_flag_key(message.from_user.id))
    await message.answer(texts.CANCELLED)


@router.message(Command("profile", "edit"))
async def cmd_profile(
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


@router.message(Command("pause"))
async def cmd_pause(message: Message, session: AsyncSession, redis: Redis) -> None:
    if message.from_user is None:
        return
    try:
        paused = await profiles_service.toggle_pause(session, redis, message.from_user.id)
    except profiles_service.ProfileError as error:
        await message.answer(str(error))
        return
    await message.answer(texts.PAUSED_ON if paused else texts.PAUSED_OFF)


@router.message(Command("delete"))
async def cmd_delete(message: Message, bot: Bot, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    profile = await profiles_service.get_profile(session, message.from_user.id)
    if not profiles_service.is_ready(profile):
        await message.answer(texts.NEED_PROFILE)
        return
    await ask_delete(bot, message.from_user.id)
