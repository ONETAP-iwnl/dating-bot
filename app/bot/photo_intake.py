"""Приём фото от пользователя: скачивание, обработка, сохранение (раздел 8.1 ТЗ).

Общий код для регистрации и редактирования анкеты. Обработку делаем в потоке
(asyncio.to_thread), а не отдельной задачей воркера: пользователь сразу видит результат.
Число одновременных обработок ограничено семафором, чтобы не перегрузить процессор.
"""

import asyncio
import io
from dataclasses import dataclass
from datetime import UTC, datetime

import aiohttp
from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError
from aiogram.types import Message, PhotoSize
from redis.asyncio import Redis
from redis.exceptions import LockError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import texts
from app.core.logging import get_logger
from app.services import photos as photos_service
from app.services import profiles as profiles_service
from app.services.image_scan import scan_image
from app.services.photo_moderation import PhotoModerationResult, moderate_photo
from app.services.profile_logs import add_log
from app.services.imaging import ImageError, process_image
from app.storage.base import PhotoStorage

log = get_logger("photo_intake")

UPLOADS_PER_DAY = 20  # раздел 8.3 ТЗ
MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024
DOWNLOAD_TIMEOUT = 60  # секунд на одну попытку
DOWNLOAD_ATTEMPTS = 3
_PROCESSING = asyncio.Semaphore(2)


async def _with_scan(moderation: PhotoModerationResult, image: bytes) -> PhotoModerationResult:
    """Добавляет к решению автомодерации результат поиска QR и рекламного текста на фото."""
    async with _PROCESSING:
        scan = await asyncio.to_thread(scan_image, image)
    if not scan.reasons:
        return moderation
    reasons = [moderation.reason] if moderation.manual_review else []
    reasons.extend(scan.reasons)
    return PhotoModerationResult(True, moderation.categories + scan.reasons, "; ".join(reasons))


async def _download(bot: Bot, tg_photo: PhotoSize) -> io.BytesIO | None:
    """Скачивает фото с серверов Telegram. При тайм-ауте пробует ещё раз, а не падает."""
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        buffer = io.BytesIO()
        try:
            await bot.download(tg_photo, destination=buffer, timeout=DOWNLOAD_TIMEOUT)
            return buffer
        except (TimeoutError, TelegramNetworkError, aiohttp.ClientError) as error:
            log.warning(
                "photo_download_failed", attempt=attempt, error=type(error).__name__
            )
            await asyncio.sleep(1)
    return None


def replace_flag_key(user_id: int) -> str:
    return f"replace_pending:{user_id}"


@dataclass(frozen=True)
class IntakeResult:
    ok: bool
    text: str  # что ответить пользователю
    count: int = 0  # сколько фото в анкете после операции


def _fail(text: str) -> IntakeResult:
    return IntakeResult(ok=False, text=text)


async def intake_photo(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    max_photos: int,
    openai_api_key: str = "",
    photo_moderation_enabled: bool = True,
    photo_scan_enabled: bool = True,
) -> IntakeResult:
    assert message.from_user is not None and message.photo
    user_id = message.from_user.id
    tg_photo = message.photo[-1]  # самый большой размер

    if tg_photo.file_size and tg_photo.file_size > MAX_DOWNLOAD_BYTES:
        return _fail(texts.PHOTO_TOO_BIG)

    # Суточный лимит загрузок (считаем и неудачные попытки)
    counter_key = f"uploads:{user_id}:{datetime.now(UTC):%Y%m%d}"
    uploads = await redis.incr(counter_key)
    if uploads == 1:
        await redis.expire(counter_key, 86400)
    if uploads > UPLOADS_PER_DAY:
        return _fail(texts.PHOTO_DAILY_LIMIT)

    buffer = await _download(bot, tg_photo)
    if buffer is None:
        return _fail(texts.PHOTO_DOWNLOAD_FAILED)

    async with _PROCESSING:
        try:
            processed = await asyncio.to_thread(process_image, buffer.getvalue())
        except ImageError as error:
            return _fail(str(error))

    # Готовая анкета: любое изменение фото идёт на ручное подтверждение. Стёртая анкета
    # (человек удалил её и регистрируется заново) в счёт не идёт: у неё действует
    # обычная автомодерация, иначе помеченное фото одобрялось бы без проверки.
    has_profile = profiles_service.is_ready(await profiles_service.get_profile(session, user_id))

    moderation = await moderate_photo(
        processed.main, openai_api_key, enabled=photo_moderation_enabled
    )
    if photo_scan_enabled:
        moderation = await _with_scan(moderation, processed.main)
    log.info(
        "photo_moderated",
        user_id=user_id,
        manual_review=moderation.manual_review,
        reason=moderation.reason,
    )
    try:
        # Блокировка на пользователя: фото из альбома обрабатываются параллельно,
        # а счётчик и позиции должны считаться по очереди
        async with redis.lock(f"photolock:{user_id}", timeout=60, blocking_timeout=30):
            # «Заменить все»: старые фото стираются, когда пришло первое новое
            if await redis.getdel(replace_flag_key(user_id)):
                await photos_service.clear_photos(session, user_id)
                await redis.delete(f"photo_manual_review:{user_id}")
            await photos_service.add_photo(
                session,
                storage,
                user_id,
                processed,
                tg_file_id=tg_photo.file_id,
                tg_unique_id=tg_photo.file_unique_id,
                max_photos=max_photos,
            )
            count = len(await photos_service.list_photos(session, user_id))
    except photos_service.PhotoError as error:
        return _fail(str(error))
    except LockError:
        return _fail(texts.PHOTO_BUSY)

    if moderation.manual_review and not has_profile:
        await redis.set(f"photo_manual_review:{user_id}", "1")

    # Любое изменение фото уже существующей анкеты требует ручного подтверждения.
    if has_profile:
        await profiles_service.mark_for_review(session, user_id)

    log_manual = moderation.manual_review or has_profile
    log_details = moderation.reason
    if has_profile:
        log_details = "Фото изменено; анкета направлена на ручную модерацию. " + moderation.reason
    try:
        await add_log(
            session, user_id, "photo_upload",
            "manual_review" if log_manual else "auto_approved",
            log_details,
        )
    except Exception:
        log.exception("photo_moderation_log_failed", user_id=user_id)
    return IntakeResult(
        ok=True,
        text=texts.PHOTO_ADDED.format(count=count, max=max_photos),
        count=count,
    )
