"""Жалоба на анкету из ленты, входящих оценок, уведомлений и матчей (раздел 6.1 ТЗ)."""

from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import callbacks, feed_flow, keyboards, texts
from app.bot.states import ComplaintStates
from app.services import complaints as complaints_service
from app.services import feed as feed_service
from app.services import ratings as ratings_service
from app.storage.base import PhotoStorage

router = Router(name="user_complaints")


async def _may_complain(session: AsyncSession, redis: Redis, viewer_id: int, target_id: int, mode: str) -> bool:
    if mode == "m":
        return await feed_service.is_matched(session, viewer_id, target_id)
    return await feed_service.may_act(session, redis, viewer_id, target_id)


async def _safe_delete(bot: Bot, chat_id: int, message_id: int | None) -> None:
    if message_id is None:
        return
    try:
        await bot.delete_message(chat_id, message_id)
    except TelegramBadRequest:
        pass  # сообщение уже удалено или старше 48 часов


async def _submit(
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    settings: dict[str, Any],
    user_id: int,
    target_id: int,
    mode: str,
    code: str,
    comment: str | None,
    card_id: int | None,
    reasons_id: int | None,
) -> str:
    """Записывает жалобу и показывает следующий шаг. Возвращает текст для пользователя."""
    reason = complaints_service.REASON_CODES[code]
    result = await complaints_service.create(session, user_id, target_id, reason, comment, settings)
    await _safe_delete(bot, user_id, reasons_id)

    if result == complaints_service.LIMIT:
        return texts.COMPLAINT_LIMIT
    if result == complaints_service.UNAVAILABLE:
        return texts.COMPLAINT_UNAVAILABLE

    if mode in ("f", "i"):
        # Жалоба заменяет оценку: анкета больше не появится в ленте и во входящих
        await ratings_service.skip(session, user_id, target_id)
        await _safe_delete(bot, user_id, card_id)
        await feed_flow.advance(bot, session, redis, storage, user_id, mode, settings)
    elif mode == "n" and card_id is not None:
        try:
            await bot.edit_message_reply_markup(user_id, card_id, reply_markup=None)
        except TelegramBadRequest:
            pass
    if result == complaints_service.DUPLICATE:
        return texts.COMPLAINT_DUPLICATE
    return texts.COMPLAINT_SENT


@router.callback_query(F.data.regexp(callbacks.COMPLAINT_PATTERN))
async def on_complaint(
    callback: CallbackQuery, session: AsyncSession, redis: Redis
) -> None:
    parsed = callbacks.parse_complaint(callback.data)
    message = callback.message if isinstance(callback.message, Message) else None
    if parsed is None or message is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    target_id, mode = parsed
    if not await _may_complain(session, redis, callback.from_user.id, target_id, mode):
        await callback.answer(texts.STALE_BUTTON)
        return
    # Причины приходят ответом на карточку: так по ответу видно, какую карточку заменить
    await message.reply(texts.COMPLAINT_ASK_REASON, reply_markup=keyboards.reasons_kb(target_id, mode))
    await callback.answer()


@router.callback_query(F.data == callbacks.CANCEL_COMPLAINT)
async def on_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass
    await callback.answer()


@router.callback_query(F.data.regexp(callbacks.REASON_PATTERN))
async def on_reason(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    parsed = callbacks.parse_reason(callback.data)
    message = callback.message if isinstance(callback.message, Message) else None
    if parsed is None or message is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    target_id, code, mode = parsed
    user_id = callback.from_user.id
    if not await _may_complain(session, redis, user_id, target_id, mode):
        await callback.answer(texts.STALE_BUTTON)
        return

    card_id = message.reply_to_message.message_id if message.reply_to_message else None
    if code == "ot":
        # «Другое»: можно приписать комментарий
        await state.set_state(ComplaintStates.comment)
        await state.update_data(
            target_id=target_id, mode=mode, card_id=card_id, reasons_id=message.message_id
        )
        await message.edit_text(texts.COMPLAINT_ASK_COMMENT, reply_markup=keyboards.comment_kb())
        await callback.answer()
        return

    text = await _submit(
        bot, session, redis, photo_storage, app_settings, user_id, target_id, mode, code,
        None, card_id, message.message_id,
    )
    await callback.answer(text)


async def _finish_comment(
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    settings: dict[str, Any],
    user_id: int,
    comment: str | None,
) -> str | None:
    data = await state.get_data()
    await state.clear()
    if "target_id" not in data:
        return None
    return await _submit(
        bot, session, redis, storage, settings, user_id, data["target_id"], data["mode"], "ot",
        comment, data.get("card_id"), data.get("reasons_id"),
    )


@router.callback_query(ComplaintStates.comment, F.data == "cc:skip")
async def on_no_comment(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    text = await _finish_comment(
        bot, state, session, redis, photo_storage, app_settings, callback.from_user.id, None
    )
    await callback.answer(text or texts.STALE_BUTTON)


@router.message(ComplaintStates.comment, F.text)
async def on_comment(
    message: Message,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    if message.from_user is None or message.text is None:
        return
    text = await _finish_comment(
        bot, state, session, redis, photo_storage, app_settings, message.from_user.id, message.text
    )
    if text:
        await message.answer(text)


@router.message(ComplaintStates.comment)
async def on_comment_not_text(message: Message) -> None:
    await message.answer(texts.NEED_TEXT)
