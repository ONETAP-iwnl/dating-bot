"""Append-only журнал событий анкет для админ-панели."""
from datetime import datetime
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import ProfileLog, User


async def add_log(session: AsyncSession, user_id: int, event: str, result: str, details: str | None = None) -> None:
    session.add(ProfileLog(user_id=user_id, event=event, result=result, details=details))
    await session.commit()


async def latest_logs(session: AsyncSession, limit: int = 15, offset: int = 0):
    rows = (await session.execute(
        select(ProfileLog, User.username)
        .outerjoin(User, User.id == ProfileLog.user_id)
        .order_by(ProfileLog.created_at.desc(), ProfileLog.id.desc())
        .limit(limit).offset(offset)
    )).all()
    total = int(await session.scalar(select(func.count()).select_from(ProfileLog)) or 0)
    return rows, total
