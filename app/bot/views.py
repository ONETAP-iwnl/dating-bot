"""Общие экраны: «Моя анкета» и предпросмотр. Используются несколькими роутерами."""

from aiogram import Bot
from aiogram.types import Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import cards, keyboards, texts
from app.bot.captions import card_caption
from app.services import photos as photos_service
from app.services import profiles as profiles_service
from app.services import ratings as ratings_service
from app.storage.base import PhotoStorage



async def show_my_profile(
    bot: Bot,
    chat_id: int,
    user_id: int,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    index: int = 0,
    *,
    edit: Message | None = None,
) -> bool:
    """Показывает свою анкету: все фото альбомом, кнопки отдельным сообщением."""
    profile = await profiles_service.get_profile(session, user_id)
    if not profiles_service.is_ready(profile):
        await bot.send_message(chat_id, texts.NEED_PROFILE)
        return False

    photos = await photos_service.list_photos(session, user_id)
    paused = await profiles_service.effective_status(profile, redis) == "paused"
    status = texts.STATUS_PAUSED if paused else texts.STATUS_ACTIVE
    count, average = await ratings_service.received_stats(session, user_id)

    if count and average is not None:
        rated = texts.MY_RATINGS.format(
            count=count, times=texts.times_word(count), average=f"{average:.1f}"
        )
    else:
        rated = texts.MY_RATINGS_NONE

    footer = f"{rated}\n{status}"
    caption = card_caption(
        profile.nickname, profile.age, profile.group_name, profile.description, footer
    )
    markup = keyboards.profile_kb(len(photos), 0, paused)

    if edit is not None:
        try:
            await edit.delete()
        except Exception:
            pass

    if not photos:
        await bot.send_message(chat_id, caption, reply_markup=markup)
    elif len(photos) == 1:
        await cards.send_photo_card(
            bot, chat_id, photos[0], session, storage, caption, markup
        )
    else:
        await cards.send_album(bot, chat_id, photos[:3], session, storage, caption)
        await bot.send_message(chat_id, "Управление анкетой:", reply_markup=markup)

    return True



async def show_draft_preview(
    bot: Bot,
    chat_id: int,
    user_id: int,
    session: AsyncSession,
    storage: PhotoStorage,
    data: dict,
) -> None:
    """Предпросмотр анкеты перед публикацией (данные берутся из FSM)."""
    caption = card_caption(
        data["nickname"], data["age"], data["group"], data.get("description")
    )
    photos = await photos_service.list_photos(session, user_id)
    if len(photos) == 1:
        await cards.send_photo_card(bot, chat_id, photos[0], session, storage, caption)
    elif photos:
        await cards.send_album(bot, chat_id, photos, session, storage, caption)
    else:
        await bot.send_message(chat_id, caption)
