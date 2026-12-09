"""Доставка уведомлений из таблицы outbox (раздел 7 ТЗ).

Бот в одной транзакции пишет оценку, матч и строку outbox. Эта задача раз в несколько секунд
забирает готовые строки и отправляет сообщения, соблюдая лимиты Telegram.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from redis.asyncio import Redis
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot import cards, keyboards, texts
from app.bot.feed_view import build_card
from app.core.logging import get_logger
from app.models import Outbox, User
from app.services.settings import SettingsService
from app.storage.base import PhotoStorage

log = get_logger("delivery")

BATCH_LIMIT = 20  # сообщений за один запуск (запуск раз в 5 с, это ниже лимита Telegram ~30/с)
MAX_ATTEMPTS = 5
LOCK_KEY = "outbox:lock"
LOCK_TTL = 60
KEEP_DAYS = 7


async def _deliver(
    bot: Bot,
    session: AsyncSession,
    storage: PhotoStorage,
    row: Outbox,
    settings: dict[str, Any],
) -> None:
    """Отправляет одно сообщение. Исключения Telegram обрабатывает вызывающий код."""
    payload = row.payload
    if row.type == "digest":
        await bot.send_message(
            row.user_id,
            texts.DIGEST.format(count=int(payload.get("count", 1))),
            reply_markup=keyboards.digest_kb(),
        )
        return

    mode = "n" if row.type == "incoming_rating" else "m"
    other_id = int(payload["from_id"] if row.type == "incoming_rating" else payload["other_id"])
    view = await build_card(session, row.user_id, other_id, mode, 0, settings)
    if view is None:
        # Анкета за это время скрыта, удалена или на паузе: уведомлять не о чем
        log.info("outbox_skipped", id=row.id, type=row.type)
        return
    await cards.send_photo_card(bot, row.user_id, view.photo, session, storage, view.caption, view.markup)


async def _mark_blocked(session: AsyncSession, user_id: int) -> None:
    await session.execute(update(User).where(User.id == user_id).values(is_blocked_bot=True))


async def process_outbox(ctx) -> int:
    """Отправляет готовые к отправке строки outbox. Возвращает число отправленных."""
    cache: Redis = ctx["cache"]
    # Запуски не должны пересекаться: иначе одно сообщение уйдёт дважды
    if not await cache.set(LOCK_KEY, "1", nx=True, ex=LOCK_TTL):
        return 0

    bot: Bot = ctx["bot"]
    session_factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    settings_service: SettingsService = ctx["settings"]
    storage: PhotoStorage = ctx["storage"]
    sent = 0
    try:
        settings = await settings_service.get_all()
        for _ in range(BATCH_LIMIT):
            async with session_factory() as session:
                row = (
                    await session.execute(
                        select(Outbox)
                        .where(Outbox.status == "pending", Outbox.send_after <= datetime.now(UTC))
                        .order_by(Outbox.id)
                        .limit(1)
                        .with_for_update(skip_locked=True)
                    )
                ).scalar_one_or_none()
                if row is None:
                    break
                row_id, user_id = row.id, row.user_id
                try:
                    await _deliver(bot, session, storage, row, settings)
                    row.status = "sent"
                    sent += 1
                except TelegramRetryAfter as error:
                    # Telegram просит подождать: ничего не теряем, пробуем позже и прекращаем запуск
                    row.send_after = datetime.now(UTC) + timedelta(seconds=error.retry_after + 1)
                    await session.commit()
                    log.warning("outbox_retry_after", seconds=error.retry_after)
                    break
                except TelegramForbiddenError:
                    # Пользователь заблокировал бота: больше не пишем и не показываем его в ленте
                    row.status = "failed"
                    await _mark_blocked(session, user_id)
                except TelegramBadRequest as error:
                    row.status = "failed"
                    log.warning("outbox_bad_request", id=row_id, error=str(error))
                except (TelegramAPIError, OSError) as error:
                    row.attempts += 1
                    if row.attempts >= MAX_ATTEMPTS:
                        row.status = "failed"
                    else:
                        delay = 10 * 2**row.attempts
                        row.send_after = datetime.now(UTC) + timedelta(seconds=delay)
                    log.warning("outbox_error", id=row_id, attempts=row.attempts, error=str(error))
                await session.commit()
    finally:
        await cache.delete(LOCK_KEY)
    if sent:
        log.info("outbox_sent", count=sent)
    return sent


async def cleanup_outbox(ctx) -> int:
    """Раз в сутки удаляет отправленные и неудавшиеся строки старше KEEP_DAYS дней."""
    border = datetime.now(UTC) - timedelta(days=KEEP_DAYS)
    async with ctx["session_factory"]() as session:
        result = await session.execute(
            delete(Outbox).where(Outbox.status.in_(("sent", "failed")), Outbox.created_at < border)
        )
        await session.commit()
    log.info("outbox_cleaned", removed=result.rowcount)
    return result.rowcount
