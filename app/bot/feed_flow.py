"""Показ ленты, входящих оценок и матчей. Общий код для кнопок меню и обработчиков карточек."""

import json
from datetime import UTC, datetime
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import cards, keyboards, texts
from app.bot.feed_view import build_card
from app.core import feed_cycle
from app.services import feed as feed_service
from app.services import profiles as profiles_service
from app.storage.base import PhotoStorage

MAX_SHOW_ATTEMPTS = 5



async def present(
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    viewer_id: int,
    target_id: int,
    mode: str,
    settings: dict[str, Any],
    replace: Message | None,
) -> bool:
    """Показывает все фото анкеты альбомом, кнопки — отдельным сообщением."""
    attached = bool(await redis.exists(feed_service.message_key(viewer_id, target_id)))
    view = await build_card(session, viewer_id, target_id, mode, 0, settings, attached)
    if view is None:
        return False

    if mode in ("f", "i"):
        await feed_service.set_current(redis, viewer_id, target_id)
    if mode == "f":
        await feed_service.bump_views(session, target_id)

    album_key = f"feed:album:{viewer_id}:{mode}"

    # Удаляем предыдущие фотографии альбома.
    old_ids = await redis.get(album_key)
    if old_ids:
        try:
            for message_id in json.loads(old_ids):
                try:
                    await bot.delete_message(viewer_id, int(message_id))
                except TelegramBadRequest:
                    pass
        finally:
            await redis.delete(album_key)

    # Удаляем старое сообщение с кнопками.
    if replace is not None:
        try:
            await replace.delete()
        except TelegramBadRequest:
            pass

    if len(view.photos) >= 2:
        sent = await cards.send_album(
            bot, viewer_id, view.photos[:3], session, storage, view.caption
        )
        await redis.set(
            album_key,
            json.dumps([message.message_id for message in sent]),
            ex=86400,
        )
        await bot.send_message(
            viewer_id, "Оцените анкету:", reply_markup=view.markup
        )
    else:
        await cards.send_photo_card(
            bot, viewer_id, view.photos[0], session, storage,
            view.caption, view.markup
        )

    if mode == "i":
        # Открытая карточка в списке «Мне поставили оценки» больше не показывается
        await feed_service.mark_incoming_seen(session, viewer_id, target_id)
    return True




async def advance(
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    viewer_id: int,
    mode: str,
    settings: dict[str, Any],
    replace: Message | None = None,
) -> bool:
    """Показывает следующую анкету и удаляет предыдущую."""
    viewer = await profiles_service.get_profile(session, viewer_id)

    for _ in range(MAX_SHOW_ATTEMPTS):
        if mode == "f":
            target_id = await feed_service.next_target(session, redis, viewer, settings)
        else:
            target_id = await feed_service.first_incoming(session, viewer_id, settings)

        if target_id is None:
            break

        if await present(
            bot, session, redis, storage, viewer_id,
            target_id, mode, settings, replace
        ):
            return True

    # Удаляем предыдущий альбом.
    album_key = f"feed:album:{viewer_id}:{mode}"
    old_ids = await redis.get(album_key)

    if old_ids:
        for message_id in json.loads(old_ids):
            try:
                await bot.delete_message(viewer_id, int(message_id))
            except TelegramBadRequest:
                pass
        await redis.delete(album_key)

    if replace is not None:
        try:
            await replace.delete()
        except TelegramBadRequest:
            pass

    if mode == "f":
        # Лента закончилась: запоминаем момент, от него идёт отсчёт до отката (FEED_RESET_HOURS)
        exhausted_at = await feed_service.mark_exhausted(session, viewer_id)
        if exhausted_at is None:
            await bot.send_message(viewer_id, texts.FEED_EMPTY)
        else:
            left = feed_cycle.remaining(
                exhausted_at, datetime.now(UTC), settings["FEED_RESET_HOURS"]
            )
            await bot.send_message(
                viewer_id, texts.FEED_EMPTY_WAIT.format(wait=feed_cycle.format_wait(left))
            )
    else:
        await bot.send_message(viewer_id, texts.INCOMING_EMPTY)
    return False


async def start_feed(
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    viewer_id: int,
    settings: dict[str, Any],
) -> None:
    profile = await profiles_service.get_profile(session, viewer_id)
    if not profiles_service.is_ready(profile):
        await bot.send_message(viewer_id, texts.NEED_PROFILE)
        return
    # Смотреть ленту можно только при активной анкете (раздел 4.2 ТЗ)
    if await profiles_service.effective_status(profile, redis) == "paused":
        await bot.send_message(viewer_id, texts.FEED_PAUSED)
        return
    if not profiles_service.is_approved(profile):
        await bot.send_message(viewer_id, texts.PENDING_APPROVAL)
        return
    await advance(bot, session, redis, storage, viewer_id, "f", settings)


async def start_incoming(
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    viewer_id: int,
    settings: dict[str, Any],
) -> None:
    profile = await profiles_service.get_profile(session, viewer_id)
    if not profiles_service.is_ready(profile):
        await bot.send_message(viewer_id, texts.NEED_PROFILE)
        return
    if not profiles_service.is_approved(profile):
        await bot.send_message(viewer_id, texts.PENDING_APPROVAL)
        return
    count = await feed_service.count_incoming(session, viewer_id, settings)
    if count == 0:
        await bot.send_message(viewer_id, texts.INCOMING_EMPTY)
        return
    await bot.send_message(viewer_id, texts.INCOMING_HEADER.format(count=count))
    await advance(bot, session, redis, storage, viewer_id, "i", settings)


async def show_matches(bot: Bot, session: AsyncSession, user_id: int) -> None:
    profile = await profiles_service.get_profile(session, user_id)
    if not profiles_service.is_ready(profile):
        await bot.send_message(user_id, texts.NEED_PROFILE)
        return
    matches = await feed_service.list_matches(session, user_id)
    if not matches:
        await bot.send_message(user_id, texts.MATCHES_EMPTY)
        return
    await bot.send_message(
        user_id,
        f"{texts.MATCHES_HEADER.format(count=len(matches))}\n{texts.MATCHES_HINT}",
        reply_markup=keyboards.matches_kb(matches),
    )
