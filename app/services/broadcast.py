"""Рассылка от админа всем пользователям. Без зависимостей от aiogram.

Рассылка ставится в outbox одним запросом (по строке на человека), дальше её отправляет
воркер в общем потоке уведомлений, но после срочных (оценки, матчи, ответы поддержки).
"""

import json

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Broadcast, Outbox, User
from app.services import moderation as moderation_service
from app.services.validation import ValidationError

MAX_LENGTH = 3500  # символов видимого текста
MAX_HTML_LENGTH = 4000  # лимит Telegram на сообщение — 4096, с запасом

ENQUEUE_SQL = text(
    """
    INSERT INTO outbox (user_id, type, payload, send_after)
    SELECT id, 'broadcast', CAST(:payload AS jsonb), now()
    FROM users
    WHERE is_blocked_bot = false
    """
)


def check_text(plain: str, html_text: str) -> str:
    """Проверяет текст рассылки и возвращает его HTML-вид (форматирование админа сохраняется)."""
    if not plain.strip():
        raise ValidationError("Текст рассылки не может быть пустым.")
    if len(plain) > MAX_LENGTH or len(html_text) > MAX_HTML_LENGTH:
        raise ValidationError(
            f"Слишком длинный текст: {len(plain)} из {MAX_LENGTH} символов (с разметкой не больше {MAX_HTML_LENGTH})."
        )
    return html_text.strip()


async def audience(session: AsyncSession) -> int:
    """Кому уйдёт рассылка: все, кто не заблокировал бота."""
    return int(
        await session.scalar(
            select(func.count()).select_from(User).where(User.is_blocked_bot.is_(False))
        )
        or 0
    )


async def create(session: AsyncSession, admin_id: int, html_text: str) -> Broadcast:
    broadcast = Broadcast(admin_id=admin_id, text=html_text)
    session.add(broadcast)
    await session.flush()
    payload = json.dumps({"text": html_text, "bid": broadcast.id}, ensure_ascii=False)
    result = await session.execute(ENQUEUE_SQL, {"payload": payload})
    broadcast.total = int(result.rowcount or 0)
    await moderation_service.log_action(
        session, admin_id, "broadcast", None, f"#{broadcast.id} · {broadcast.total} чел."
    )
    await session.commit()
    return broadcast


async def progress(session: AsyncSession, broadcast_id: int) -> dict[str, int]:
    """Сколько сообщений рассылки в каждом статусе: pending, sent, failed."""
    rows = await session.execute(
        select(Outbox.status, func.count())
        .where(Outbox.type == "broadcast", Outbox.payload["bid"].astext == str(broadcast_id))
        .group_by(Outbox.status)
    )
    result = {"pending": 0, "sent": 0, "failed": 0}
    for status, count in rows.all():
        result[status] = int(count)
    return result
