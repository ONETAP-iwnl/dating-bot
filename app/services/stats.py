"""Статистика для админ-панели (раздел 7.2 ТЗ). Без зависимостей от aiogram.

Показатели считаются SQL-запросами по основным таблицам. Результат для админа кэшируется
в Redis на 5 минут; суточные срезы пишет ночная задача воркера в daily_stats.
"""

import asyncio
import json
import os
from datetime import UTC, date, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import and_, exists, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    Complaint,
    DailyStat,
    Interaction,
    Match,
    Outbox,
    Photo,
    Profile,
    User,
    UserActivity,
)

CACHE_TTL = 300
PERIODS = {"d": 1, "w": 7, "m": 30, "a": None}  # сутки, неделя, месяц, всё время (дни)
AGE_GROUPS = (("18–20", 18, 20), ("21–23", 21, 23), ("24–27", 24, 27), ("28+", 28, 200))


def _filled():
    """Анкета «заполнена»: есть возраст и статус не черновик и не удалена."""
    return and_(
        Profile.age > 0, Profile.status.in_(("active", "paused", "shadow_banned", "auto_hidden"))
    )


def _since(period: str, now: datetime) -> datetime | None:
    days = PERIODS[period]
    return None if days is None else now - timedelta(days=days)


def dir_size(path: str) -> int:
    """Размер каталога в байтах (синхронно, вызывать через to_thread)."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass  # файл удалили во время подсчёта
    return total


async def _users(session: AsyncSession, since: datetime | None, today: date) -> dict[str, Any]:
    def active(days: int):
        return select(func.count(func.distinct(UserActivity.user_id))).where(
            UserActivity.date > today - timedelta(days=days)
        )

    new_stmt = select(func.count()).select_from(User)
    if since is not None:
        new_stmt = new_stmt.where(User.created_at >= since)

    genders = (
        await session.execute(select(Profile.gender, func.count()).where(_filled()).group_by(Profile.gender))
    ).all()
    buckets = [
        func.count().filter(Profile.age.between(low, high)).label(title)
        for title, low, high in AGE_GROUPS
    ]
    ages = (await session.execute(select(*buckets).where(_filled()))).one()
    top = (
        await session.execute(
            select(func.max(Profile.group_name), func.count())
            .where(_filled(), Profile.group_norm != "")
            .group_by(Profile.group_norm)
            .order_by(func.count().desc())
            .limit(10)
        )
    ).all()
    return {
        "total": await session.scalar(select(func.count()).select_from(User)),
        "new": await session.scalar(new_stmt),
        "dau": await session.scalar(active(1)),
        "wau": await session.scalar(active(7)),
        "mau": await session.scalar(active(30)),
        "with_profile": await session.scalar(select(func.count()).select_from(Profile).where(_filled())),
        "paused": await session.scalar(
            select(func.count()).select_from(Profile).where(Profile.status == "paused")
        ),
        "blocked_bot": await session.scalar(
            select(func.count()).select_from(User).where(User.is_blocked_bot.is_(True))
        ),
        "genders": {gender: count for gender, count in genders},
        "ages": {title: count for (title, _, _), count in zip(AGE_GROUPS, ages, strict=True)},
        "top_groups": [[name, count] for name, count in top],
    }


async def _ratings(session: AsyncSession, since: datetime | None) -> dict[str, Any]:
    def period(stmt):
        return stmt if since is None else stmt.where(Interaction.created_at >= since)

    rates = Interaction.kind == "rate"
    real = and_(rates, Interaction.muted.is_(False))
    kinds = dict(
        (
            await session.execute(
                period(select(Interaction.kind, func.count()).group_by(Interaction.kind))
            )
        ).all()
    )
    average = await session.scalar(period(select(func.avg(Interaction.score)).where(real)))
    distribution = dict(
        (
            await session.execute(
                period(
                    select(Interaction.score, func.count()).where(real).group_by(Interaction.score)
                )
            )
        ).all()
    )
    mine = aliased(Interaction)
    answered_stmt = select(func.count()).select_from(Interaction).where(
        real,
        exists().where(mine.viewer_id == Interaction.target_id, mine.target_id == Interaction.viewer_id),
    )
    total_real = await session.scalar(period(select(func.count()).select_from(Interaction).where(real)))
    matches_stmt = select(func.count()).select_from(Match)
    if since is not None:
        matches_stmt = matches_stmt.where(Match.created_at >= since)
    return {
        "rates": kinds.get("rate", 0),
        "skips": kinds.get("skip", 0),
        "average": float(average) if average is not None else None,
        "distribution": {str(score): count for score, count in distribution.items()},
        "matches": await session.scalar(matches_stmt),
        "answered": await session.scalar(period(answered_stmt)),
        "real_total": total_real,
    }


async def _moderation(session: AsyncSession, since: datetime | None) -> dict[str, Any]:
    def created(stmt):
        return stmt if since is None else stmt.where(Complaint.created_at >= since)

    def decided(stmt):
        stmt = stmt.where(Complaint.decided_at.is_not(None))
        return stmt if since is None else stmt.where(Complaint.decided_at >= since)

    seconds = func.extract("epoch", Complaint.decided_at - Complaint.created_at)
    by_status = dict(
        (await session.execute(created(select(Complaint.status, func.count()).group_by(Complaint.status)))).all()
    )
    average = await session.scalar(decided(select(func.avg(seconds))))
    per_moderator = (
        await session.execute(
            decided(
                select(Complaint.decided_by, User.username, func.count(), func.avg(seconds))
                .join(User, User.id == Complaint.decided_by)
                .group_by(Complaint.decided_by, User.username)
                .order_by(func.count().desc())
            )
        )
    ).all()
    return {
        "by_status": by_status,
        "avg_seconds": float(average) if average is not None else None,
        "banned_total": await session.scalar(
            select(func.count()).select_from(Profile).where(Profile.status == "shadow_banned")
        ),
        "moderators": [
            [user_id, username, count, float(avg) if avg is not None else None]
            for user_id, username, count, avg in per_moderator
        ],
    }


async def _infra(session: AsyncSession, photo_dir: str, now: datetime) -> dict[str, Any]:
    return {
        "photos": await session.scalar(
            select(func.count()).select_from(Photo).where(Photo.deleted_at.is_(None))
        ),
        "photo_bytes": await asyncio.to_thread(dir_size, photo_dir),
        "db_bytes": await session.scalar(text("SELECT pg_database_size(current_database())")),
        "delivery_errors_24h": await session.scalar(
            select(func.count())
            .select_from(Outbox)
            .where(Outbox.status == "failed", Outbox.created_at > now - timedelta(hours=24))
        ),
    }


async def collect(
    session: AsyncSession, redis: Redis, period: str, photo_dir: str, *, use_cache: bool = True
) -> dict[str, Any]:
    """Все показатели за период (d, w, m, a). Кэш в Redis на 5 минут."""
    if period not in PERIODS:
        raise ValueError(f"неизвестный период: {period}")
    key = f"stats:{period}"
    if use_cache:
        cached = await redis.get(key)
        if cached:
            return json.loads(cached)
    now = datetime.now(UTC)
    since = _since(period, now)
    data = {
        "period": period,
        "built_at": now.isoformat(timespec="seconds"),
        "users": await _users(session, since, now.date()),
        "ratings": await _ratings(session, since),
        "moderation": await _moderation(session, since),
        "infra": await _infra(session, photo_dir, now),
    }
    await redis.set(key, json.dumps(data), ex=CACHE_TTL)
    return data


# --- суточные срезы -----------------------------------------------------------------------------


async def snapshot_day(session: AsyncSession, day: date) -> dict[str, Any]:
    """Метрики за календарные сутки (UTC) и запись в daily_stats."""
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    end = start + timedelta(days=1)

    def between(column):
        return and_(column >= start, column < end)

    async def count(model, condition) -> int:
        return int(await session.scalar(select(func.count()).select_from(model).where(condition)) or 0)

    metrics = {
        "total_users": await count(User, User.created_at < end),
        "new_users": await count(User, between(User.created_at)),
        "dau": int(
            await session.scalar(
                select(func.count(func.distinct(UserActivity.user_id))).where(UserActivity.date == day)
            )
            or 0
        ),
        "rates": await count(Interaction, and_(Interaction.kind == "rate", between(Interaction.created_at))),
        "skips": await count(Interaction, and_(Interaction.kind == "skip", between(Interaction.created_at))),
        "matches": await count(Match, between(Match.created_at)),
        "complaints": await count(Complaint, between(Complaint.created_at)),
        "decisions": await count(Complaint, between(Complaint.decided_at)),
        "banned_total": await count(Profile, Profile.status == "shadow_banned"),
    }
    stmt = insert(DailyStat).values(date=day, metrics=metrics)
    await session.execute(
        stmt.on_conflict_do_update(index_elements=["date"], set_={"metrics": metrics})
    )
    await session.commit()
    return metrics

