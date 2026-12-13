"""Сообщения модератора или админа пользователю (в одну сторону). Без зависимостей от aiogram.

Сообщение, запись в журнал модерации и уведомление в outbox сохраняются в одной транзакции.
Пользователь получает короткое уведомление «Вам пришло сообщение от модератора» с кнопкой;
сам текст показывается только после нажатия.
"""

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Outbox, StaffMessage, User
from app.services import moderation as moderation_service
from app.services.moderation import ModerationError
from app.services.validation import ValidationError

MAX_LENGTH = 1000


def clean_text(raw: str) -> str:
    value = raw.replace("\r\n", "\n").strip()
    if not value:
        raise ValidationError("Сообщение не может быть пустым.")
    if len(value) > MAX_LENGTH:
        raise ValidationError(f"Слишком длинное сообщение: {len(value)} из {MAX_LENGTH} символов.")
    return value


async def send(session: AsyncSession, sender_id: int, user_id: int, text: str) -> int:
    """Сохраняет сообщение и ставит уведомление в очередь. Возвращает id сообщения."""
    if sender_id == user_id:
        raise ModerationError("Нельзя написать самому себе.")
    if await session.get(User, user_id) is None:
        raise ModerationError("Пользователь не найден.")
    message = StaffMessage(sender_id=sender_id, user_id=user_id, text=clean_text(text))
    session.add(message)
    await session.flush()
    session.add(Outbox(user_id=user_id, type="staff_message", payload={"id": message.id}))
    await moderation_service.log_action(session, sender_id, "staff_message", user_id, message.text)
    await session.commit()
    return message.id


async def read(session: AsyncSession, user_id: int, message_id: int) -> str | None:
    """Текст сообщения для адресата. Помечает прочитанным. Чужие сообщения не отдаёт."""
    text = await session.scalar(
        select(StaffMessage.text).where(
            StaffMessage.id == message_id, StaffMessage.user_id == user_id
        )
    )
    if text is None:
        return None
    await session.execute(
        update(StaffMessage)
        .where(StaffMessage.id == message_id, StaffMessage.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    await session.commit()
    return text
