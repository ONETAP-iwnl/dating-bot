"""Лента анкет, входящие оценки и матчи (разделы 4.2, 4.3, 5.4 ТЗ). Без зависимостей от aiogram.

Лента для каждого зрителя — очередь id в Redis (`feed:{user_id}`), которая пополняется,
когда в ней остаётся меньше QUEUE_MIN. Перед показом каждый кандидат перепроверяется,
потому что за время ожидания он мог уйти на паузу, в бан или уже получить оценку.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import BigInteger, and_, case, cast, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Interaction, Match, Outbox, Profile, User
from app.services.ordering import interleave

QUEUE_MIN = 5
QUEUE_FETCH = 20
WAITING_FETCH = 6
QUEUE_TTL = 1800
CURRENT_TTL = 3600
MAX_POP_ATTEMPTS = 30


def queue_key(user_id: int) -> str:
    return f"feed:{user_id}"


def current_key(user_id: int) -> str:
    return f"cur:{user_id}"


def message_key(viewer_id: int, target_id: int) -> str:
    """Сообщение, которое человек прикрепил к будущей оценке («💌 Написать»)."""
    return f"pm:{viewer_id}:{target_id}"


# --- подбор кандидатов ------------------------------------------------------------------------


def _conditions(viewer: Profile, settings: dict[str, Any]) -> list:
    """Жёсткие фильтры ленты (раздел 5.4 ТЗ). Запрос должен содержать Profile и User."""
    now = datetime.now(UTC)
    skip_border = now - timedelta(days=settings["SKIP_RETURN_DAYS"])
    active_border = now - timedelta(days=settings["INACTIVE_DAYS"])

    # Алиас обязателен: в запросе «ждущих» таблица interactions уже присоединена
    seen_by_me = aliased(Interaction)
    # Оценённых прячем, но только оценки текущего круга: после отката (feed_reset_at)
    # старые оценки анкету не прячут, и её можно оценить заново
    rated_now = seen_by_me.kind == "rate"
    if viewer.feed_reset_at is not None:
        rated_now = and_(rated_now, seen_by_me.created_at > viewer.feed_reset_at)
    # Пропущенные (жалоба) возвращаются только через SKIP_RETURN_DAYS и откатом не сбрасываются
    skipped_now = and_(seen_by_me.kind == "skip", seen_by_me.created_at > skip_border)
    seen = exists().where(
        seen_by_me.viewer_id == viewer.user_id,
        seen_by_me.target_id == Profile.user_id,
        or_(rated_now, skipped_now),
    )
    # С теми, с кем уже взаимная симпатия, ленту не тратим
    matched = exists().where(
        Match.user_a == func.least(cast(viewer.user_id, BigInteger), Profile.user_id),
        Match.user_b == func.greatest(cast(viewer.user_id, BigInteger), Profile.user_id),
    )
    conditions = [
        Profile.user_id != viewer.user_id,
        Profile.status == "active",
        # Анкета, которую ещё не одобрили, в ленте не видна
        Profile.approved_at.is_not(None),
        Profile.age > 0,
        Profile.nickname != "",
        or_(Profile.looking_for == "any", Profile.looking_for == viewer.gender),
        User.is_blocked_bot.is_(False),
        User.last_active_at > active_border,
        ~seen,
        ~matched,
    ]
    if viewer.looking_for != "any":
        conditions.append(Profile.gender == viewer.looking_for)
    if settings["PREMODERATION"]:
        # Включена премодерация: в ленте только анкеты, которые модератор уже одобрил
        conditions.append(Profile.needs_review.is_(False))
    return conditions


async def _candidates(
    session: AsyncSession,
    viewer: Profile,
    settings: dict[str, Any],
    *,
    limit: int,
    exclude: set[int] | None = None,
    only_id: int | None = None,
) -> list[int]:
    stmt = (
        select(Profile.user_id)
        .join(User, User.id == Profile.user_id)
        .where(*_conditions(viewer, settings))
    )
    if exclude:
        stmt = stmt.where(Profile.user_id.notin_(list(exclude)))
    if only_id is not None:
        stmt = stmt.where(Profile.user_id == only_id)
    # Старые анкеты (оценённые в прошлом круге) идут после тех, кого человек ещё не видел
    rated_before = aliased(Interaction)
    already_rated = case(
        (
            exists().where(
                rated_before.viewer_id == viewer.user_id,
                rated_before.target_id == Profile.user_id,
                rated_before.kind == "rate",
            ),
            1,
        ),
        else_=0,
    )
    stmt = stmt.order_by(
        already_rated.asc(),
        (Profile.group_norm == viewer.group_norm).desc(),  # сначала своя группа
        Profile.views_count.asc(),  # потом те, кого меньше показывали
        func.random(),
    ).limit(limit)
    return list((await session.execute(stmt)).scalars())


async def _waiting(
    session: AsyncSession,
    viewer: Profile,
    settings: dict[str, Any],
    *,
    limit: int,
    exclude: set[int] | None = None,
) -> list[int]:
    """Те, кто уже оценил зрителя и ждёт ответа (подходящие под фильтры ленты)."""
    stmt = (
        select(Profile.user_id)
        .join(User, User.id == Profile.user_id)
        .join(
            Interaction,
            and_(Interaction.viewer_id == Profile.user_id, Interaction.target_id == viewer.user_id),
        )
        .where(
            *_conditions(viewer, settings),
            Interaction.kind == "rate",
            Interaction.muted.is_(False),
            Interaction.score >= settings["NOTIFY_MIN_SCORE"],
        )
    )
    if exclude:
        stmt = stmt.where(Profile.user_id.notin_(list(exclude)))
    stmt = stmt.order_by(Interaction.created_at.asc()).limit(limit)
    return list((await session.execute(stmt)).scalars())


async def _refill(
    session: AsyncSession, redis: Redis, viewer: Profile, settings: dict[str, Any]
) -> None:
    key = queue_key(viewer.user_id)
    exclude = {int(x) for x in await redis.lrange(key, 0, -1)}
    current = await redis.get(current_key(viewer.user_id))
    if current is not None:
        exclude.add(int(current))
    waiting = await _waiting(session, viewer, settings, limit=WAITING_FETCH, exclude=exclude)
    base = await _candidates(
        session, viewer, settings, limit=QUEUE_FETCH, exclude=exclude | set(waiting)
    )
    ids = interleave(base, waiting)
    if ids:
        await redis.rpush(key, *ids)
        await redis.expire(key, QUEUE_TTL)


async def next_target(
    session: AsyncSession, redis: Redis, viewer: Profile, settings: dict[str, Any]
) -> int | None:
    """Следующая анкета для показа или None, если смотреть больше нечего."""
    key = queue_key(viewer.user_id)
    for _ in range(MAX_POP_ATTEMPTS):
        if await redis.llen(key) < QUEUE_MIN:
            await _refill(session, redis, viewer, settings)
        raw = await redis.lpop(key)
        if raw is None:
            return None
        target_id = int(raw)
        # Перепроверка: кандидат мог устареть, пока ждал в очереди
        if await _candidates(session, viewer, settings, limit=1, only_id=target_id):
            return target_id
    return None


async def bump_views(session: AsyncSession, target_id: int) -> None:
    await session.execute(
        update(Profile).where(Profile.user_id == target_id).values(views_count=Profile.views_count + 1)
    )
    await session.commit()


# --- круги ленты: конец ленты и откат ------------------------------------------------------------


async def mark_exhausted(session: AsyncSession, user_id: int) -> datetime | None:
    """Лента закончилась: запоминаем момент (первый, пока не будет отката).

    Возвращает момент, от которого идёт отсчёт до отката."""
    result = await session.execute(
        update(Profile)
        .where(Profile.user_id == user_id)
        .values(feed_exhausted_at=func.coalesce(Profile.feed_exhausted_at, func.now()))
        .returning(Profile.feed_exhausted_at)
    )
    value = result.scalar_one_or_none()
    await session.commit()
    return value


async def has_candidates(session: AsyncSession, viewer: Profile, settings: dict[str, Any]) -> bool:
    return bool(await _candidates(session, viewer, settings, limit=1))


async def reset_due_feeds(
    session: AsyncSession, redis: Redis, settings: dict[str, Any]
) -> list[int]:
    """Откат ленты у тех, у кого прошло FEED_RESET_HOURS часов после её конца.

    Каждому, у кого появилось что смотреть, ставится уведомление «анкеты снова доступны».
    Возвращает id людей, которым откат сделан."""
    border = datetime.now(UTC) - timedelta(hours=settings["FEED_RESET_HOURS"])
    result = await session.execute(
        update(Profile)
        .where(Profile.feed_exhausted_at.is_not(None), Profile.feed_exhausted_at <= border)
        .values(feed_reset_at=func.now(), feed_exhausted_at=None)
        .returning(Profile.user_id)
    )
    user_ids = [int(x) for x in result.scalars()]
    await session.commit()

    for user_id in user_ids:
        # Очередь строилась до отката и не знает про старые анкеты
        await redis.delete(queue_key(user_id))
        viewer = await session.get(Profile, user_id, populate_existing=True)
        user = await session.get(User, user_id)
        if (
            viewer is None
            or user is None
            or user.is_blocked_bot
            or viewer.status != "active"
            or viewer.approved_at is None
            or not await has_candidates(session, viewer, settings)
        ):
            continue
        session.add(Outbox(user_id=user_id, type="feed_refresh", payload={}))
    await session.commit()
    return user_ids


async def mark_incoming_seen(session: AsyncSession, viewer_id: int, rater_id: int) -> None:
    """Человек открыл карточку из «Мне поставили оценки»: больше в списке её не показываем."""
    await session.execute(
        update(Interaction)
        .where(
            Interaction.viewer_id == rater_id,
            Interaction.target_id == viewer_id,
            Interaction.kind == "rate",
            Interaction.seen_at.is_(None),
        )
        .values(seen_at=func.now())
    )
    await session.commit()


# --- какую карточку сейчас можно оценить --------------------------------------------------------


async def set_current(redis: Redis, viewer_id: int, target_id: int) -> None:
    await redis.set(current_key(viewer_id), target_id, ex=CURRENT_TTL)


async def may_act(session: AsyncSession, redis: Redis, viewer_id: int, target_id: int) -> bool:
    """Оценить можно только карточку, которую бот показал этому пользователю сейчас,
    или того, кто сам его оценил (присланное уведомление, список входящих)."""
    current = await redis.get(current_key(viewer_id))
    if current is not None and int(current) == target_id:
        return True
    has_incoming = await session.scalar(
        select(
            exists().where(
                Interaction.viewer_id == target_id,
                Interaction.target_id == viewer_id,
                Interaction.kind == "rate",
                Interaction.muted.is_(False),
            )
        )
    )
    return bool(has_incoming)


# --- входящие оценки ----------------------------------------------------------------------------


def _incoming_stmt(viewer_id: int, settings: dict[str, Any]):
    """Оценки, поставленные зрителю, на которые он ещё не ответил."""
    mine = aliased(Interaction)
    answered = exists().where(mine.viewer_id == viewer_id, mine.target_id == Interaction.viewer_id)
    return (
        select(Interaction.viewer_id, Interaction.score)
        .join(Profile, Profile.user_id == Interaction.viewer_id)
        .where(
            Interaction.target_id == viewer_id,
            Interaction.kind == "rate",
            Interaction.muted.is_(False),
            Interaction.score >= settings["INCOMING_MIN_SCORE"],
            # Что человек уже открыл в «Мне поставили оценки», второй раз не показываем
            Interaction.seen_at.is_(None),
            Profile.status == "active",
            Profile.age > 0,
            Profile.nickname != "",
            ~answered,
        )
    )


async def count_incoming(session: AsyncSession, viewer_id: int, settings: dict[str, Any]) -> int:
    subquery = _incoming_stmt(viewer_id, settings).subquery()
    return int(await session.scalar(select(func.count()).select_from(subquery)) or 0)


async def first_incoming(
    session: AsyncSession, viewer_id: int, settings: dict[str, Any]
) -> int | None:
    """Кто оценил зрителя последним и ещё не получил ответа."""
    stmt = _incoming_stmt(viewer_id, settings).order_by(Interaction.created_at.desc()).limit(1)
    row = (await session.execute(stmt)).first()
    return int(row.viewer_id) if row else None


async def incoming_ids(
    session: AsyncSession, viewer_id: int, settings: dict[str, Any], limit: int = 200
) -> list[int]:
    """Все неотвеченные входящие оценки, новые первыми. По ним листают «Мне поставили оценки»."""
    stmt = _incoming_stmt(viewer_id, settings).order_by(Interaction.created_at.desc()).limit(limit)
    return [int(row.viewer_id) for row in (await session.execute(stmt)).all()]


async def incoming_message(session: AsyncSession, viewer_id: int, rater_id: int) -> str | None:
    """Сообщение, которое rater прикрепил к своей оценке."""
    return await session.scalar(
        select(Interaction.message).where(
            Interaction.viewer_id == rater_id,
            Interaction.target_id == viewer_id,
            Interaction.kind == "rate",
            Interaction.muted.is_(False),
        )
    )


async def incoming_score(session: AsyncSession, viewer_id: int, rater_id: int) -> int | None:
    return await session.scalar(
        select(Interaction.score).where(
            Interaction.viewer_id == rater_id,
            Interaction.target_id == viewer_id,
            Interaction.kind == "rate",
            Interaction.muted.is_(False),
        )
    )


# --- матчи --------------------------------------------------------------------------------------


async def list_matches(
    session: AsyncSession, user_id: int, limit: int = 20
) -> list[tuple[int, str, int]]:
    """Матчи пользователя: (id, ник, возраст). Забаненных и стёртых не показываем."""
    partner = case((Match.user_a == user_id, Match.user_b), else_=Match.user_a)
    stmt = (
        select(Profile.user_id, Profile.nickname, Profile.age)
        .select_from(Match)
        .join(Profile, Profile.user_id == partner)
        .where(
            or_(Match.user_a == user_id, Match.user_b == user_id),
            Profile.status.in_(("active", "paused")),
            Profile.age > 0,
        )
        .order_by(Match.created_at.desc())
        .limit(limit)
    )
    return [(row.user_id, row.nickname, row.age) for row in (await session.execute(stmt)).all()]


async def is_matched(session: AsyncSession, user_id: int, other_id: int) -> bool:
    low, high = sorted((user_id, other_id))
    return bool(
        await session.scalar(select(exists().where(Match.user_a == low, Match.user_b == high)))
    )
