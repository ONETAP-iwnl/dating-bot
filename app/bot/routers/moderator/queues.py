"""Очереди модератора: жалобы, проверка анкет, теневой бан, поиск (раздел 6 ТЗ).

Формат callback_data: md:* — меню и списки, mc:* — решение по жалобам, mr:* — проверка анкеты,
mb:* — действия с найденной анкетой. Доступ закрыт RoleFilter на уровне роутера.
"""

import math

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, mod_view, texts
from app.bot.routers.moderator.menu import send_menu
from app.bot.states import ModStates
from app.services import moderation as moderation_service
from app.services import profiles as profiles_service
from app.services.complaints import clean_comment
from app.services.moderation import ModerationError
from app.storage.base import PhotoStorage

router = Router(name="moderator_queues")


def _target(callback: CallbackQuery) -> int | None:
    """Идентификатор анкеты — последний сегмент callback_data."""
    try:
        return int((callback.data or "").rsplit(":", 1)[1])
    except (IndexError, ValueError):
        return None


async def _finish_message(callback: CallbackQuery, text: str) -> None:
    """Заменяет текст сообщения с кнопками на итог решения (кнопки пропадают)."""
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(text)
        except TelegramBadRequest:
            pass


# --- меню ---------------------------------------------------------------------------------------


@router.callback_query(F.data == "md:menu")
async def on_menu(callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    await callback.answer()
    await send_menu(bot, session, callback.from_user.id)


# --- жалобы -------------------------------------------------------------------------------------


async def show_next_complaint(
    bot: Bot, session: AsyncSession, storage: PhotoStorage, moderator_id: int
) -> None:
    target_id = await moderation_service.open_next_complaint(session, moderator_id)
    if target_id is None:
        await bot.send_message(
            moderator_id, texts.MOD_EMPTY_COMPLAINTS, reply_markup=keyboards.back_to_menu_kb()
        )
        return
    await mod_view.send_profile(bot, session, storage, moderator_id, target_id)
    summary = await moderation_service.complaint_summary(session, target_id)
    await bot.send_message(
        moderator_id,
        mod_view.complaint_text(summary),
        reply_markup=keyboards.complaint_decision_kb(target_id),
    )


@router.callback_query(F.data == "md:c")
async def on_open_complaints(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, photo_storage: PhotoStorage
) -> None:
    await callback.answer()
    await show_next_complaint(bot, session, photo_storage, callback.from_user.id)


@router.callback_query(F.data.regexp(r"^mc:(?:ban|ok):\d+$"))
async def on_complaint_decision(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    photo_storage: PhotoStorage,
) -> None:
    target_id = _target(callback)
    if target_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    ban = (callback.data or "").startswith("mc:ban:")
    data = await state.get_data()
    # Комментарий действует только на ту анкету, для которой его писали
    comment = data.get("comment") if data.get("target_id") == target_id else None
    try:
        decided = await moderation_service.decide_complaints(
            session, callback.from_user.id, target_id, ban, comment
        )
    except ModerationError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await state.clear()
    if decided:
        await callback.answer()
        await _finish_message(callback, texts.MOD_DECIDED_BAN if ban else texts.MOD_DECIDED_DISMISS)
    else:
        await callback.answer(texts.MOD_ALREADY)
        await _finish_message(callback, texts.MOD_ALREADY)
    await show_next_complaint(bot, session, photo_storage, callback.from_user.id)


@router.callback_query(F.data.regexp(r"^mc:cm:\d+$"))
async def on_comment_request(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    target_id = _target(callback)
    if target_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    await state.set_state(ModStates.comment)
    await state.update_data(target_id=target_id)
    await callback.answer()
    await bot.send_message(callback.from_user.id, texts.MOD_ASK_COMMENT)


@router.message(ModStates.comment, F.text)
async def on_comment_text(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    target_id = data.get("target_id")
    comment = clean_comment(message.text)
    if target_id is None or comment is None:
        await state.clear()
        return
    # Состояние снимаем, а комментарий оставляем в данных до решения
    await state.set_state(None)
    await state.update_data(comment=comment)
    await message.answer(texts.MOD_COMMENT_SAVED, reply_markup=keyboards.complaint_decision_kb(target_id))


# --- проверка анкет -----------------------------------------------------------------------------


async def show_review(
    bot: Bot, session: AsyncSession, storage: PhotoStorage, moderator_id: int, after_id: int = 0
) -> None:
    target_id = await moderation_service.next_review(session, after_id)
    if target_id is None:
        await bot.send_message(
            moderator_id, texts.MOD_EMPTY_REVIEWS, reply_markup=keyboards.back_to_menu_kb()
        )
        return
    await mod_view.send_profile(bot, session, storage, moderator_id, target_id)
    total = await moderation_service.count_reviews(session)
    await bot.send_message(
        moderator_id,
        f"🆕 Проверка анкеты. В очереди: {total}",
        reply_markup=keyboards.review_kb(target_id),
    )


@router.callback_query(F.data == "md:r")
async def on_open_reviews(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, photo_storage: PhotoStorage
) -> None:
    await callback.answer()
    await show_review(bot, session, photo_storage, callback.from_user.id)


@router.callback_query(F.data.regexp(r"^mr:(?:ok|ban|nx):\d+$"))
async def on_review_decision(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, photo_storage: PhotoStorage
) -> None:
    target_id = _target(callback)
    action = (callback.data or "").split(":")[1]
    if target_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    moderator_id = callback.from_user.id
    try:
        if action == "ok":
            await moderation_service.approve(session, moderator_id, target_id)
            result = texts.MOD_APPROVED_OK
        elif action == "ban":
            await moderation_service.ban(session, moderator_id, target_id)
            result = texts.MOD_BANNED_OK
        else:
            result = texts.MOD_BTN_NEXT
    except ModerationError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await callback.answer()
    await _finish_message(callback, result)
    await show_review(bot, session, photo_storage, moderator_id, after_id=target_id)


# --- теневой бан: список, поиск, ручные действия ------------------------------------------------


@router.callback_query(F.data.regexp(r"^md:b:\d+$"))
async def on_banned_list(callback: CallbackQuery, session: AsyncSession) -> None:
    page = int((callback.data or "md:b:0").rsplit(":", 1)[1])
    total = await moderation_service.count_banned(session)
    if not isinstance(callback.message, Message):
        await callback.answer(texts.STALE_BUTTON)
        return
    if total == 0:
        await callback.answer()
        await callback.message.edit_text(texts.MOD_EMPTY_BANNED, reply_markup=keyboards.back_to_menu_kb())
        return
    pages = math.ceil(total / moderation_service.PAGE_SIZE)
    page = min(page, pages - 1)
    rows = await moderation_service.list_banned(session, page)
    await callback.answer()
    try:
        await callback.message.edit_text(
            texts.MOD_BANNED_LIST_HEADER.format(count=total),
            reply_markup=keyboards.banned_list_kb(rows, page, pages),
        )
    except TelegramBadRequest:
        pass  # то же содержимое: нажали ту же страницу


async def show_person(
    bot: Bot, session: AsyncSession, storage: PhotoStorage, moderator_id: int, target_id: int
) -> None:
    profile = await profiles_service.get_profile(session, target_id)
    if profile is None:
        await bot.send_message(moderator_id, texts.MOD_NO_PROFILE, reply_markup=keyboards.back_to_menu_kb())
        return
    await mod_view.send_profile(bot, session, storage, moderator_id, target_id)
    role, history, flagged = await moderation_service.person_info(session, target_id)
    await bot.send_message(
        moderator_id,
        mod_view.person_text(role, history, flagged),
        reply_markup=keyboards.person_kb(target_id, profile.status, profile.needs_review),
    )


@router.callback_query(F.data.regexp(r"^mb:open:\d+$"))
async def on_open_banned(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, photo_storage: PhotoStorage
) -> None:
    target_id = _target(callback)
    if target_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    await callback.answer()
    await show_person(bot, session, photo_storage, callback.from_user.id, target_id)


@router.callback_query(F.data.regexp(r"^mb:(?:un|ban|ap):\d+$"))
async def on_person_action(
    callback: CallbackQuery, session: AsyncSession, redis: Redis
) -> None:
    target_id = _target(callback)
    action = (callback.data or "").split(":")[1]
    if target_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    moderator_id = callback.from_user.id
    try:
        if action == "un":
            changed = await moderation_service.unban(session, redis, moderator_id, target_id)
            result = texts.MOD_UNBANNED_OK
        elif action == "ban":
            changed = await moderation_service.ban(session, moderator_id, target_id)
            result = texts.MOD_BANNED_OK
        else:
            changed = await moderation_service.approve(session, moderator_id, target_id)
            result = texts.MOD_APPROVED_OK
    except ModerationError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await callback.answer()
    await _finish_message(callback, result if changed else texts.MOD_ALREADY)


@router.callback_query(F.data == "md:s")
async def on_search_request(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.set_state(ModStates.search)
    await callback.answer()
    await bot.send_message(callback.from_user.id, texts.MOD_ASK_SEARCH)


@router.message(ModStates.search, F.text)
async def on_search_query(
    message: Message,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    photo_storage: PhotoStorage,
) -> None:
    if message.from_user is None or message.text is None:
        return
    target_id = await moderation_service.find_user(session, message.text)
    if target_id is None:
        await message.answer(texts.MOD_NOT_FOUND)
        return
    await state.clear()
    await show_person(bot, session, photo_storage, message.from_user.id, target_id)
