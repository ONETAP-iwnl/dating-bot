"""Карточки анкет и отправка фото в Telegram.

Фото показываем по file_id (диск и канал сервера не нагружаются). Если file_id перестал
работать, перезаливаем файл с диска и запоминаем новый file_id (раздел 8.2 ТЗ).
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, InlineKeyboardMarkup, InputMediaPhoto, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.captions import card_caption, esc  # noqa: F401  (реэкспорт для хендлеров)
from app.core.logging import get_logger
from app.models import Photo
from app.services.imaging import webp_to_jpeg
from app.storage.base import PhotoStorage

log = get_logger("cards")


async def _from_disk(storage: PhotoStorage, photo: Photo) -> BufferedInputFile:
    data = await storage.read(photo.path)
    jpeg = await asyncio.to_thread(webp_to_jpeg, data)
    return BufferedInputFile(jpeg, filename=f"{photo.id}.jpg")


async def _remember(session: AsyncSession, photo: Photo, sent: Any) -> None:
    """Запоминает file_id, который Telegram выдал при перезаливке."""
    if isinstance(sent, Message) and sent.photo:
        photo.tg_file_id = sent.photo[-1].file_id
        photo.tg_file_unique_id = sent.photo[-1].file_unique_id
        await session.commit()


async def _with_restore(
    photo: Photo,
    session: AsyncSession,
    storage: PhotoStorage,
    send: Callable[[str | BufferedInputFile], Awaitable[Any]],
) -> Any:
    if photo.tg_file_id:
        try:
            return await send(photo.tg_file_id)
        except TelegramBadRequest as error:
            if "not modified" in str(error):
                return None
            log.warning("photo_file_id_failed", photo_id=str(photo.id), error=str(error))
    sent = await send(await _from_disk(storage, photo))
    await _remember(session, photo, sent)
    return sent


async def send_photo_card(
    bot: Bot,
    chat_id: int,
    photo: Photo,
    session: AsyncSession,
    storage: PhotoStorage,
    caption: str,
    markup: InlineKeyboardMarkup | None = None,
) -> Message:
    return await _with_restore(
        photo,
        session,
        storage,
        lambda source: bot.send_photo(chat_id, source, caption=caption, reply_markup=markup),
    )


async def edit_photo_card(
    message: Message,
    photo: Photo,
    session: AsyncSession,
    storage: PhotoStorage,
    caption: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    await _with_restore(
        photo,
        session,
        storage,
        lambda source: message.edit_media(
            InputMediaPhoto(media=source, caption=caption, parse_mode="HTML"), reply_markup=markup
        ),
    )



async def send_album(
    bot: Bot,
    chat_id: int,
    photos: list[Photo],
    session: AsyncSession,
    storage: PhotoStorage,
    caption: str,
) -> list[Message]:
    """Отправляет несколько фото одним альбомом и возвращает сообщения."""

    def build(sources: list) -> list[InputMediaPhoto]:
        return [
            InputMediaPhoto(
                media=source,
                caption=caption if i == 0 else None,
                parse_mode="HTML",
            )
            for i, source in enumerate(sources)
        ]

    if all(p.tg_file_id for p in photos):
        try:
            return await bot.send_media_group(
                chat_id, build([p.tg_file_id for p in photos])
            )
        except TelegramBadRequest as error:
            log.warning("album_file_id_failed", error=str(error))

    sources = [await _from_disk(storage, p) for p in photos]
    sent = await bot.send_media_group(chat_id, build(sources))

    for photo, message in zip(photos, sent, strict=False):
        if message.photo:
            photo.tg_file_id = message.photo[-1].file_id
            photo.tg_file_unique_id = message.photo[-1].file_unique_id

    await session.commit()
    return sent
