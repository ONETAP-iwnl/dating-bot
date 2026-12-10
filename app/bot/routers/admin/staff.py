"""Управление модераторами (раздел 7.3 ТЗ)."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.bot.states import AdminStates
from app.models import User
from app.services import moderation as moderation_service
from app.services import staff as staff_service
from app.services.moderation import ModerationError

router = Router(name="admin_staff")


def _name(user: User) -> str:
    return f"@{escape(user.username)}" if user.username else str(user.id)


async def _notify(bot: Bot, user_id: int, text: str, role: str) -> None:
    """Сообщаем человеку о смене роли и обновляем ему главное меню."""
    try:
        await bot.send_message(user_id, text, reply_markup=keyboards.main_menu(role))
    except TelegramAPIError:
        pass  # человек мог заблокировать бота: роль всё равно изменена


async def _send_list(bot: Bot, session: AsyncSession, chat_id: int) -> None:
    moderators = await staff_service.list_moderators(session)
    if not moderators:
        text = texts.ADMIN_MODS_EMPTY
    else:
        text = texts.ADMIN_MODS_HEADER.format(count=len(moderators))
    await bot.send_message(chat_id, text, reply_markup=keyboards.moderators_kb(moderators))


@router.callback_query(F.data == "ad:mods")
async def on_list(callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    await callback.answer()
    await _send_list(bot, session, callback.from_user.id)


@router.callback_query(F.data == "ad:ma")
async def on_add_request(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.set_state(AdminStates.moderator)
    await callback.answer()
    await bot.send_message(callback.from_user.id, texts.ADMIN_ASK_MOD)


@router.message(AdminStates.moderator, F.text)
async def on_add_input(
    message: Message, bot: Bot, state: FSMContext, session: AsyncSession, redis: Redis
) -> None:
    if message.from_user is None or message.text is None:
        return
    target_id = await moderation_service.find_user(session, message.text)
    if target_id is None:
        await message.answer(texts.MOD_NOT_FOUND)
        return
    try:
        user = await staff_service.add_moderator(session, redis, message.from_user.id, target_id)
    except ModerationError as error:
        await message.answer(str(error))
        return
    await state.clear()
    await message.answer(texts.ADMIN_MOD_ADDED.format(name=_name(user)))
    await _notify(bot, target_id, texts.MOD_GRANTED, "moderator")
    await _send_list(bot, session, message.from_user.id)


@router.callback_query(F.data.regexp(r"^ad:mr:\d+$"))
async def on_remove(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, redis: Redis
) -> None:
    target_id = int((callback.data or "").rsplit(":", 1)[1])
    try:
        user = await staff_service.remove_moderator(session, redis, callback.from_user.id, target_id)
    except ModerationError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await callback.answer()
    await bot.send_message(callback.from_user.id, texts.ADMIN_MOD_REMOVED.format(name=_name(user)))
    await _notify(bot, target_id, texts.MOD_REVOKED, "user")
    await _send_list(bot, session, callback.from_user.id)
