
"""Журнал событий анкет для админ-панели."""
from sqlalchemy import func, select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Photo, Profile, ProfileLog, User


async def build_profile_snapshot(session: AsyncSession, user_id: int) -> dict | None:
    profile = await session.get(Profile, user_id, populate_existing=True)
    user = await session.get(User, user_id)

    photos = (await session.scalars(
        select(Photo)
        .where(Photo.user_id == user_id, Photo.deleted_at.is_(None))
        .order_by(Photo.position)
    )).all()

    if profile is None:
        return None

    return {
        "user_id": user_id,
        "username": user.username if user else None,
        "nickname": profile.nickname,
        "age": profile.age,
        "gender": profile.gender,
        "looking_for": profile.looking_for,
        "group_name": profile.group_name,
        "description": profile.description,
        "status": profile.status,
        "needs_review": profile.needs_review,
        "approved": profile.approved_at is not None,
        "photos": [
            {"file_id": photo.tg_file_id, "position": photo.position}
            for photo in photos[:3] if photo.tg_file_id
        ],
    }


async def add_log(
    session: AsyncSession,
    user_id: int,
    event: str,
    result: str,
    details: str | None = None,
) -> None:
    """Сохраняет снимок анкеты на момент события."""
    snapshot = await build_profile_snapshot(session, user_id)
    session.add(ProfileLog(
        user_id=user_id,
        event=event,
        result=result,
        details=details,
        snapshot=snapshot,
    ))
    await session.commit()


async def latest_logs(session: AsyncSession, limit: int = 5, offset: int = 0):
    """Последнее событие (автомодерация или решение модератора) для каждого пользователя."""
    latest_ids = (
        select(
            ProfileLog.user_id,
            func.max(ProfileLog.id).label("latest_id"),
        )
        .where(
            ProfileLog.event.in_(
                ("photo_upload", "profile_created", "profile_updated", "profile_moderation")
            )
        )
        .group_by(ProfileLog.user_id)
        .subquery()
    )

    base = (
        select(ProfileLog, User.username)
        .join(latest_ids, ProfileLog.id == latest_ids.c.latest_id)
        .outerjoin(User, User.id == ProfileLog.user_id)
    )

    total = int(await session.scalar(
        select(func.count()).select_from(latest_ids)
    ) or 0)

    rows = (await session.execute(
        base.order_by(ProfileLog.created_at.desc(), ProfileLog.id.desc())
        .limit(limit)
        .offset(offset)
    )).all()

    return rows, total


async def get_log(session: AsyncSession, log_id: int) -> ProfileLog | None:
    return await session.get(ProfileLog, log_id)



async def clear_logs(session: AsyncSession, log_ids: list[int]) -> int:
    """Удаляет всю историю пользователей, выбранных на странице."""
    if not log_ids:
        return 0

    user_ids = (
        await session.scalars(
            select(ProfileLog.user_id).where(ProfileLog.id.in_(log_ids)).distinct()
        )
    ).all()

    if not user_ids:
        return 0

    result = await session.execute(
        delete(ProfileLog).where(ProfileLog.user_id.in_(user_ids))
    )
    await session.commit()
    return int(result.rowcount or 0)
