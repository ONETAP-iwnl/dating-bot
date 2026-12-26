"""Тех. поддержка: обращения (тикеты) и переписка по ним. Без зависимостей от aiogram.

Любое изменение и уведомление в outbox пишутся в одной транзакции. Типы уведомлений:
ticket_staff — сотрудникам о новом обращении или ответе человека;
ticket_reply — человеку об ответе поддержки;
ticket_closed — человеку, если обращение закрыл сотрудник.
"""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import support_rules as rules
from app.core.roles import Role
from app.models import Outbox, Ticket, TicketMessage, User
from app.services import moderation as moderation_service


class SupportError(Exception):
    """Текст ошибки показывается человеку как есть."""


async def _staff_ids(session: AsyncSession, exclude_id: int) -> list[int]:
    rows = await session.execute(
        select(User.id).where(
            User.role.in_((Role.MODERATOR.value, Role.ADMIN.value)),
            User.is_blocked_bot.is_(False),
            User.id != exclude_id,
        )
    )
    return [int(x) for x in rows.scalars()]


async def _notify_staff(session: AsyncSession, author_id: int, ticket_id: int, is_new: bool) -> None:
    for staff_id in await _staff_ids(session, author_id):
        session.add(
            Outbox(user_id=staff_id, type="ticket_staff", payload={"id": ticket_id, "new": is_new})
        )


async def get_ticket(session: AsyncSession, ticket_id: int) -> Ticket | None:
    return await session.get(Ticket, ticket_id, populate_existing=True)


async def get_user_ticket(session: AsyncSession, user_id: int, ticket_id: int) -> Ticket | None:
    """Обращение, только если оно принадлежит этому человеку."""
    ticket = await get_ticket(session, ticket_id)
    return ticket if ticket is not None and ticket.user_id == user_id else None


async def count_active(session: AsyncSession, user_id: int) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Ticket)
            .where(Ticket.user_id == user_id, Ticket.status != "closed")
        )
        or 0
    )


async def create(session: AsyncSession, user_id: int, raw_text: str) -> Ticket:
    try:
        text = rules.clean_text(raw_text)
    except rules.SupportTextError as error:
        raise SupportError(str(error)) from None
    if await count_active(session, user_id) >= rules.MAX_ACTIVE:
        raise SupportError(
            f"У тебя уже {rules.MAX_ACTIVE} незакрытых обращения. "
            "Дождись ответа или закрой одно из них."
        )
    ticket = Ticket(user_id=user_id, subject=rules.make_subject(text), status="open")
    session.add(ticket)
    await session.flush()
    session.add(TicketMessage(ticket_id=ticket.id, sender_id=user_id, is_staff=False, text=text))
    await _notify_staff(session, user_id, ticket.id, is_new=True)
    await session.commit()
    return ticket


async def user_reply(session: AsyncSession, user_id: int, ticket_id: int, raw_text: str) -> Ticket:
    try:
        text = rules.clean_text(raw_text)
    except rules.SupportTextError as error:
        raise SupportError(str(error)) from None
    ticket = await get_user_ticket(session, user_id, ticket_id)
    if ticket is None:
        raise SupportError("Обращение не найдено.")
    if not rules.can_user_write(ticket.status):
        raise SupportError("Обращение закрыто. Создай новое, если вопрос остался.")
    previous = ticket.status
    session.add(TicketMessage(ticket_id=ticket.id, sender_id=user_id, is_staff=False, text=text))
    ticket.status = rules.status_after_user_message(previous)
    ticket.updated_at = datetime.now(UTC)
    if rules.should_notify_staff(previous):
        await _notify_staff(session, user_id, ticket.id, is_new=False)
    await session.commit()
    return ticket


async def staff_reply(session: AsyncSession, staff_id: int, ticket_id: int, raw_text: str) -> Ticket:
    try:
        text = rules.clean_text(raw_text)
    except rules.SupportTextError as error:
        raise SupportError(str(error)) from None
    ticket = await get_ticket(session, ticket_id)
    if ticket is None:
        raise SupportError("Обращение не найдено.")
    if ticket.status == "closed":
        raise SupportError("Обращение уже закрыто.")
    session.add(TicketMessage(ticket_id=ticket.id, sender_id=staff_id, is_staff=True, text=text))
    ticket.status = rules.status_after_staff_message(ticket.status)
    ticket.updated_at = datetime.now(UTC)
    session.add(Outbox(user_id=ticket.user_id, type="ticket_reply", payload={"id": ticket.id}))
    await moderation_service.log_action(
        session, staff_id, "ticket_reply", ticket.user_id, f"#{ticket.id}: {text}"
    )
    await session.commit()
    return ticket


async def close(session: AsyncSession, actor_id: int, ticket_id: int, by_staff: bool) -> Ticket:
    """Закрывает обращение. Человек закрывает только своё; сотрудник — любое."""
    ticket = await get_ticket(session, ticket_id)
    if ticket is None or (not by_staff and ticket.user_id != actor_id):
        raise SupportError("Обращение не найдено.")
    if ticket.status == "closed":
        raise SupportError("Обращение уже закрыто.")
    ticket.status = "closed"
    ticket.closed_at = datetime.now(UTC)
    ticket.closed_by = actor_id
    ticket.updated_at = datetime.now(UTC)
    if by_staff and ticket.user_id != actor_id:
        session.add(Outbox(user_id=ticket.user_id, type="ticket_closed", payload={"id": ticket.id}))
        await moderation_service.log_action(
            session, actor_id, "ticket_close", ticket.user_id, f"#{ticket.id}"
        )
    await session.commit()
    return ticket


async def list_user_tickets(session: AsyncSession, user_id: int, limit: int = 10) -> list[Ticket]:
    """Сначала незакрытые, потом закрытые; внутри — новые сверху."""
    stmt = (
        select(Ticket)
        .where(Ticket.user_id == user_id)
        .order_by((Ticket.status == "closed").asc(), Ticket.updated_at.desc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars())


PAGE_SIZE = 8


async def list_queue(
    session: AsyncSession, status: str, page: int
) -> tuple[list[Ticket], int]:
    """Очередь сотрудника: (обращения страницы, всего). Старые ждущие — первыми."""
    total = int(
        await session.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == status))
        or 0
    )
    order = Ticket.updated_at.asc() if status == "open" else Ticket.updated_at.desc()
    stmt = (
        select(Ticket)
        .where(Ticket.status == status)
        .order_by(order)
        .offset(page * PAGE_SIZE)
        .limit(PAGE_SIZE)
    )
    return list((await session.execute(stmt)).scalars()), total


async def count_waiting(session: AsyncSession) -> int:
    """Обращения, которые ждут ответа сотрудника."""
    return int(
        await session.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == "open"))
        or 0
    )


async def thread(session: AsyncSession, ticket_id: int, limit: int = 30) -> list[tuple[bool, str]]:
    """Последние сообщения переписки (сотрудник?, текст), старые первыми."""
    rows = (
        await session.execute(
            select(TicketMessage.is_staff, TicketMessage.text)
            .where(TicketMessage.ticket_id == ticket_id)
            .order_by(TicketMessage.id.desc())
            .limit(limit)
        )
    ).all()
    return [(bool(r[0]), r[1]) for r in reversed(rows)]
