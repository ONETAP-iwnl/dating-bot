"""Подача жалоб и автоскрытие (раздел 6.1 и 6.5 ТЗ). Без зависимостей от aiogram."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Complaint, Profile
from app.core.complaint_rules import REASON_CODES, REASON_TITLES, clean_comment  # noqa: F401
from app.services import profiles as profiles_service

# Результаты create(): created, duplicate (уже есть открытая жалоба), limit, unavailable
CREATED = "created"
DUPLICATE = "duplicate"
LIMIT = "limit"
UNAVAILABLE = "unavailable"


async def create(
    session: AsyncSession,
    reporter_id: int,
    target_id: int,
    reason: str,
    comment: str | None,
    settings: dict[str, Any],
) -> str:
    """Записывает жалобу. Если жалобщиков за сутки набралось достаточно, скрывает анкету."""
    if reporter_id == target_id or reason not in REASON_TITLES:
        return UNAVAILABLE
    reporter = await profiles_service.get_profile(session, reporter_id)
    target = await profiles_service.get_profile(session, target_id)
    if not profiles_service.is_ready(reporter) or not profiles_service.is_ready(target):
        return UNAVAILABLE

    since = datetime.now(UTC) - timedelta(hours=24)
    sent_today = await session.scalar(
        select(func.count())
        .select_from(Complaint)
        .where(Complaint.reporter_id == reporter_id, Complaint.created_at > since)
    )
    if (sent_today or 0) >= settings["COMPLAINTS_DAILY_LIMIT"]:
        return LIMIT

    inserted = await session.execute(
        insert(Complaint)
        .values(
            reporter_id=reporter_id,
            target_id=target_id,
            reason=reason,
            comment=clean_comment(comment),
        )
        .on_conflict_do_nothing(
            index_elements=["reporter_id", "target_id"],
            index_where=text("status IN ('new', 'in_progress')"),
        )
        .returning(Complaint.id)
    )
    if inserted.scalar_one_or_none() is None:
        await session.rollback()
        return DUPLICATE

    limit = settings["AUTO_HIDE_COMPLAINTS"]
    if limit > 0 and target.status == "active":
        reporters = await session.scalar(
            select(func.count(func.distinct(Complaint.reporter_id))).where(
                Complaint.target_id == target_id,
                Complaint.created_at > since,
                Complaint.status.in_(("new", "in_progress")),
            )
        )
        if (reporters or 0) >= limit:
            await session.execute(
                update(Profile)
                .where(Profile.user_id == target_id, Profile.status == "active")
                .values(status="auto_hidden")
            )
    await session.commit()
    return CREATED
