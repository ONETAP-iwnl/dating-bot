"""Показ переписки по обращению в Тех. поддержке. Общий для человека и сотрудника."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import support_rules
from app.models import Ticket
from app.services import support as support_service


async def render_ticket(session: AsyncSession, ticket: Ticket, staff: bool) -> str:
    messages = await support_service.thread(session, ticket.id)
    labels = support_rules.STAFF_STATUS if staff else support_rules.USER_STATUS
    return support_rules.format_thread(
        ticket.id, labels[ticket.status], ticket.subject, messages, viewer_is_staff=staff
    )
