"""«💌 Написать» вместе с оценкой и чтение сообщений от модератора (раздел 4 ТЗ, расширение)."""

from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import callbacks, keyboards, texts
from app.bot.captions import esc
from app.bot.feed_view import build_card
from app.bot.states import WriteStates
from app.services import feed as feed_service
from app.services import profiles as profiles_service
from app.services import staff_messages as staff_messages_service
from app.services.validation import ValidationError, validate_message

router = Router(name="user_messages")

MESSAGE_MAX = 200  # символов в сообщении к оценке
MESSAGE_TTL = 3600  # сколько секунд прикреплённый текст ждёт оценки


@router.callback_query(F.data.regexp(callbacks.WRITE_PATTERN))
async def on_write(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
) -> None:
    parsed = callbacks.parse_write(callback.data)
    if parsed is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    target_id, mode = parsed
    viewer_id = callback.from_user.id

    if not await feed_service.may_act(session, redis, viewer_id, target_id):
        await callback.answer(texts.STALE_BUTTON)
        return
    viewer = await profiles_service.get_profile(session, viewer_id)
    if not profiles_service.is_approved(viewer):
        await callback.answer(texts.PENDING_APPROVAL, show_alert=True)
        return

    card = callback.message if isinstance(callback.message, Message) else None
    await state.set_state(WriteStates.text)
    await state.update_data(
        target_id=target_id,
        mode=mode,
        card_id=card.message_id if card else None,
    )
    await callback.answer()
    prompt = await bot.send_message(
        viewer_id,
        texts.WRITE_PROMPT.format(limit=MESSAGE_MAX),
        reply_markup=keyboards.write_cancel_kb(),
    )
    await state.update_data(prompt_id=prompt.message_id)


@router.callback_query(WriteStates.text, F.data == callbacks.WRITE_CANCEL)
async def on_write_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass


@router.callback_query(F.data == callbacks.WRITE_CANCEL)
async def on_write_cancel_stale(callback: CallbackQuery) -> None:
    await callback.answer(texts.STALE_BUTTON)


@router.message(WriteStates.text, F.text)
async def on_write_text(
    message: Message,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
    app_settings: dict[str, Any],
) -> None:
    data = await state.get_data()
    target_id = data.get("target_id")
    mode = data.get("mode", "f")
    viewer_id = message.from_user.id if message.from_user else 0
    if target_id is None or not viewer_id:
        await state.clear()
        return
    try:
        text = validate_message(message.text or "", MESSAGE_MAX)
    except ValidationError as error:
        await message.answer(f"{error}\nНапиши ещё раз или нажми «Отмена».")
        return

    # Карточка могла устареть, пока человек писал
    if not await feed_service.may_act(session, redis, viewer_id, target_id):
        await state.clear()
        await message.answer(texts.WRITE_STALE)
        return

    await redis.set(feed_service.message_key(viewer_id, target_id), text, ex=MESSAGE_TTL)
    await state.clear()
    await message.answer(texts.WRITE_SAVED)

    # На карточке кнопка меняется на «Сообщение добавлено»
    card_id = data.get("card_id")
    if card_id is not None:
        view = await build_card(session, viewer_id, target_id, mode, 0, app_settings, attached=True)
        if view is not None:
            try:
                await bot.edit_message_reply_markup(viewer_id, card_id, reply_markup=view.markup)
            except TelegramBadRequest:
                pass


@router.message(WriteStates.text)
async def on_write_not_text(message: Message) -> None:
    await message.answer(texts.WRITE_NEED_TEXT)


@router.callback_query(F.data.regexp(callbacks.STAFF_READ_PATTERN))
async def on_staff_read(callback: CallbackQuery, session: AsyncSession) -> None:
    """Пользователь нажал «Прочитать» под уведомлением от модератора."""
    message_id = callbacks.parse_staff_read(callback.data)
    if message_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    body = await staff_messages_service.read(session, callback.from_user.id, message_id)
    if body is None:
        await callback.answer(texts.STAFF_MESSAGE_GONE, show_alert=True)
        return
    await callback.answer()
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(texts.STAFF_MESSAGE.format(text=esc(body)))
        except TelegramBadRequest:
            pass

