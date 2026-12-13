"""Оценки и пропуски карточек, листание фото, список входящих оценок (раздел 4 ТЗ)."""

from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import callbacks, cards, feed_flow, texts
from app.bot.feed_view import build_card
from app.bot.states import WriteStates
from app.services import feed as feed_service
from app.services import ratings as ratings_service
from app.storage.base import PhotoStorage

router = Router(name="user_feed")


async def _after_answer(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    mode: str,
    settings: dict[str, Any],
) -> None:
    """Что показать после оценки или пропуска, в зависимости от того, откуда карточка."""
    message = callback.message if isinstance(callback.message, Message) else None
    if mode in ("f", "i"):
        await feed_flow.advance(bot, session, redis, storage, callback.from_user.id, mode, settings, message)
    elif message is not None:
        # Присланное уведомление: карточку оставляем, кнопки убираем
        try:
            await message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass


@router.callback_query(F.data.regexp(callbacks.RATE_PATTERN))
async def on_rate(
    callback: CallbackQuery,
    bot: Bot,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    parsed = callbacks.parse_rate(callback.data)
    if parsed is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    target_id, score, mode = parsed
    viewer_id = callback.from_user.id

    if not await feed_service.may_act(session, redis, viewer_id, target_id):
        await callback.answer(texts.STALE_BUTTON)
        return

    # Оценка во время ввода сообщения: ввод прекращаем, прикреплённый текст уйдёт с оценкой
    if await state.get_state() == WriteStates.text.state:
        await state.clear()
    note = await redis.getdel(feed_service.message_key(viewer_id, target_id))

    result = await ratings_service.rate(
        session, viewer_id, target_id, score, app_settings, message=note
    )
    if result.status == "unapproved":
        await callback.answer(texts.PENDING_APPROVAL, show_alert=True)
        return
    if result.status == "forbidden":
        await callback.answer(texts.FEED_PAUSED, show_alert=True)
        return
    if result.status == "unavailable":
        await callback.answer(texts.UNAVAILABLE)
    elif result.status == "rated":
        # О взаимной симпатии сообщит отдельное уведомление с кнопкой «Посмотреть»
        await callback.answer(texts.RATED.format(score=score))
    else:  # duplicate: двойное нажатие, повторную оценку не принимаем
        await callback.answer()
    await _after_answer(callback, bot, session, redis, photo_storage, mode, app_settings)


@router.callback_query(F.data.regexp(callbacks.NAV_PATTERN))
async def on_photo_nav(
    callback: CallbackQuery,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    parsed = callbacks.parse_nav(callback.data)
    message = callback.message if isinstance(callback.message, Message) else None
    if parsed is None or message is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    target_id, index, mode = parsed
    viewer_id = callback.from_user.id

    allowed = (
        await feed_service.is_matched(session, viewer_id, target_id)
        if mode == "m"
        else await feed_service.may_act(session, redis, viewer_id, target_id)
    )
    if not allowed:
        await callback.answer(texts.STALE_BUTTON)
        return
    attached = bool(await redis.exists(feed_service.message_key(viewer_id, target_id)))
    view = await build_card(session, viewer_id, target_id, mode, index, app_settings, attached)
    if view is None:
        await callback.answer(texts.UNAVAILABLE)
        return
    await cards.edit_photo_card(message, view.photo, session, photo_storage, view.caption, view.markup)
    await callback.answer()


@router.callback_query(F.data.regexp(callbacks.PAGER_PATTERN))
async def on_incoming_pager(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    """◀ ▶ в списке «Мне поставили оценки»: листаем все входящие без ответа на них."""
    parsed = callbacks.parse_pager(callback.data)
    message = callback.message if isinstance(callback.message, Message) else None
    if parsed is None or message is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    current_id, direction = parsed
    viewer_id = callback.from_user.id
    ids = await feed_service.incoming_ids(session, viewer_id, app_settings)
    if not ids:
        await callback.answer(texts.INCOMING_EMPTY)
        return
    position = ids.index(current_id) if current_id in ids else 0
    step = -1 if direction == "p" else 1
    target_id = ids[(position + step) % len(ids)]
    await callback.answer()
    if not await feed_flow.present(
        bot, session, redis, photo_storage, viewer_id, target_id, "i", app_settings, message
    ):
        await callback.answer(texts.UNAVAILABLE)


@router.callback_query(F.data == callbacks.INCOMING_OPEN)
async def on_open_incoming(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    await callback.answer()
    await feed_flow.start_incoming(
        bot, session, redis, photo_storage, callback.from_user.id, app_settings
    )


async def _open_card(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    storage: PhotoStorage,
    target_id: int,
    mode: str,
    settings: dict[str, Any],
) -> bool:
    """Присылает анкету отдельным сообщением. False, если показывать её уже нельзя."""
    view = await build_card(session, callback.from_user.id, target_id, mode, 0, settings)
    if view is None:
        await callback.answer(texts.UNAVAILABLE, show_alert=True)
        return False
    await cards.send_photo_card(
        bot, callback.from_user.id, view.photo, session, storage, view.caption, view.markup
    )
    return True


@router.callback_query(F.data.regexp(callbacks.OPEN_PATTERN))
async def on_open_view(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    """Кнопка в уведомлении: «Посмотреть, кто это» (n) или «Посмотреть» при взаимной симпатии (m)."""
    parsed = callbacks.parse_open(callback.data)
    if parsed is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    target_id, mode = parsed
    viewer_id = callback.from_user.id

    if mode == "m":
        allowed = await feed_service.is_matched(session, viewer_id, target_id)
    else:
        allowed = await feed_service.incoming_score(session, viewer_id, target_id) is not None
    if not allowed:
        await callback.answer(texts.STALE_BUTTON)
        return

    shown = await _open_card(callback, bot, session, photo_storage, target_id, mode, app_settings)
    if not shown:
        return
    await callback.answer()
    if isinstance(callback.message, Message):
        # Кнопка своё дело сделала: убираем её, текст уведомления остаётся
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass


@router.callback_query(F.data.regexp(callbacks.MATCH_PATTERN))
async def on_open_match(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict[str, Any],
) -> None:
    """Кнопка в списке «Взаимные»: открыть анкету."""
    target_id = callbacks.parse_match(callback.data)
    if target_id is None or not await feed_service.is_matched(
        session, callback.from_user.id, target_id
    ):
        await callback.answer(texts.STALE_BUTTON)
        return
    if await _open_card(callback, bot, session, photo_storage, target_id, "m", app_settings):
        await callback.answer()
