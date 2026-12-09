"""Фото анкеты в БД и на диске. Без зависимостей от aiogram."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Photo
from app.services.imaging import ProcessedPhoto, hamming
from app.storage.base import PhotoStorage
from app.storage.local import make_key

SIMILAR_PHOTO_DISTANCE = 3  # расстояние Хэмминга: меньше или равно — считаем дублем
PURGE_AFTER_HOURS = 24


class PhotoError(Exception):
    """Текст ошибки показывается пользователю как есть."""


async def list_photos(session: AsyncSession, user_id: int) -> list[Photo]:
    result = await session.execute(
        select(Photo)
        .where(Photo.user_id == user_id, Photo.deleted_at.is_(None))
        .order_by(Photo.position)
    )
    return list(result.scalars())


async def _reindex(session: AsyncSession, user_id: int) -> None:
    for index, photo in enumerate(await list_photos(session, user_id)):
        if photo.position != index:
            photo.position = index


async def add_photo(
    session: AsyncSession,
    storage: PhotoStorage,
    user_id: int,
    processed: ProcessedPhoto,
    *,
    tg_file_id: str | None,
    tg_unique_id: str | None,
    max_photos: int,
) -> Photo:
    """Добавляет фото в конец. Вызывать под блокировкой пользователя (см. photo_intake)."""
    existing = await list_photos(session, user_id)
    if len(existing) >= max_photos:
        raise PhotoError(f"В анкете уже максимум фото: {max_photos}.")
    for photo in existing:
        if photo.sha256 == processed.sha256 or (
            photo.phash and hamming(photo.phash, processed.phash) <= SIMILAR_PHOTO_DISTANCE
        ):
            raise PhotoError("Такое фото уже есть в анкете.")

    photo_id = uuid.uuid4()
    key, thumb_key = make_key(photo_id), make_key(photo_id, "_thumb")
    await storage.save(key, processed.main)
    await storage.save(thumb_key, processed.thumb)
    photo = Photo(
        id=photo_id,
        user_id=user_id,
        position=len(existing),
        path=key,
        thumb_path=thumb_key,
        tg_file_id=tg_file_id,
        tg_file_unique_id=tg_unique_id,
        sha256=processed.sha256,
        phash=processed.phash,
        bytes=len(processed.main),
        width=processed.width,
        height=processed.height,
    )
    session.add(photo)
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        await storage.delete(key)
        await storage.delete(thumb_key)
        raise
    return photo


async def delete_photo(session: AsyncSession, user_id: int, index: int) -> None:
    """Помечает фото удалённым (файл уберёт ночная задача через 24 часа)."""
    photos = await list_photos(session, user_id)
    if len(photos) <= 1:
        raise PhotoError("Нельзя удалить последнее фото: в анкете нужно хотя бы одно.")
    if not 0 <= index < len(photos):
        raise PhotoError("Такого фото уже нет.")
    photos[index].deleted_at = datetime.now(UTC)
    await session.flush()
    await _reindex(session, user_id)
    await session.commit()


async def make_main(session: AsyncSession, user_id: int, index: int) -> None:
    photos = await list_photos(session, user_id)
    if not 0 <= index < len(photos):
        raise PhotoError("Такого фото уже нет.")
    chosen = photos.pop(index)
    for new_index, photo in enumerate([chosen, *photos]):
        photo.position = new_index
    await session.commit()


async def clear_photos(session: AsyncSession, user_id: int) -> None:
    """Мягко удаляет все фото пользователя (для «заменить все»)."""
    now = datetime.now(UTC)
    for photo in await list_photos(session, user_id):
        photo.deleted_at = now
    await session.commit()


async def wipe_user_photos(session: AsyncSession, storage: PhotoStorage, user_id: int) -> None:
    """Сразу стирает все фото пользователя, включая помеченные удалёнными."""
    result = await session.execute(select(Photo).where(Photo.user_id == user_id))
    photos = list(result.scalars())
    paths = [p for photo in photos for p in (photo.path, photo.thumb_path) if p]
    await session.execute(delete(Photo).where(Photo.user_id == user_id))
    await session.commit()
    for path in paths:
        await storage.delete(path)


async def purge_deleted(
    session_factory: async_sessionmaker[AsyncSession], storage: PhotoStorage
) -> int:
    """Ночная задача воркера: убирает файлы фото, удалённых больше суток назад."""
    border = datetime.now(UTC) - timedelta(hours=PURGE_AFTER_HOURS)
    removed = 0
    async with session_factory() as session:
        result = await session.execute(
            select(Photo).where(Photo.deleted_at.is_not(None), Photo.deleted_at < border)
        )
        for photo in result.scalars():
            for path in (photo.path, photo.thumb_path):
                if path:
                    await storage.delete(path)
            await session.delete(photo)
            removed += 1
        await session.commit()
    return removed
