"""Очереди модератора, решения по жалобам, теневой бан и журнал (раздел 6 ТЗ).

Любое решение и запись в журнал moderation_actions выполняются в одной транзакции.
Сервис не зависит от aiogram.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.roles import Role
from app.models import Complaint, ModerationAction, Outbox, Profile, ProfileLog, User
from app.services import profiles as profiles_service
from app.services.profile_logs import build_profile_snapshot

CLAIM_MINUTES = 15
CLAIM_ATTEMPTS = 5
PAGE_SIZE = 8
# Жалобщик, у которого 10 и больше решённых жалоб и 80% из них отклонены (раздел 6.5 ТЗ)
FLAG_MIN_COMPLAINTS = 10
FLAG_DISMISSED_PERCENT = 80
REVIEW_STATUSES = ("active", "paused")


class ModerationError(Exception):
    """Текст ошибки показывается модератору как есть."""


def _available(moderator_id: int, now: datetime):
    """Жалобы, которые модератор может взять: новые, свои и те, у кого истекло закрепление."""
    return or_(
        Complaint.status == "new",
        and_(
            Complaint.status == "in_progress",
            or_(Complaint.assigned_until < now, Complaint.assigned_to == moderator_id),
        ),
    )


def _flagged_reporters():
    """Жалобщики с низким приоритетом: много отклонённых жалоб. Автоматических санкций нет."""
    decided = aliased(Complaint)
    return (
        select(decided.reporter_id)
        .where(decided.status.in_(("resolved_banned", "dismissed")))
        .group_by(decided.reporter_id)
        .having(
            func.count() >= FLAG_MIN_COMPLAINTS,
            func.count().filter(decided.status == "dismissed") * 100
            >= func.count() * FLAG_DISMISSED_PERCENT,
        )
    )


async def is_flagged_reporter(session: AsyncSession, user_id: int) -> bool:
    return user_id in set((await session.scalars(_flagged_reporters())).all())


async def log_action(
    session: AsyncSession,
    actor_id: int,
    action: str,
    target_id: int | None,
    comment: str | None = None,
    complaint_id: int | None = None,
) -> None:
    session.add(
        ModerationAction(
            actor_id=actor_id,
            action=action,
            target_id=target_id,
            complaint_id=complaint_id,
            comment=comment,
        )
    )


# --- очередь жалоб ------------------------------------------------------------------------------


async def count_complaint_targets(session: AsyncSession, moderator_id: int) -> int:
    now = datetime.now(UTC)
    return int(
        await session.scalar(
            select(func.count(func.distinct(Complaint.target_id))).where(
                _available(moderator_id, now)
            )
        )
        or 0
    )


async def open_next_complaint(session: AsyncSession, moderator_id: int) -> int | None:
    """Берёт следующую анкету с жалобами и закрепляет её жалобы за модератором на 15 минут.

    Порядок (раздел 6.2 ТЗ): скрытые автоматически, затем «несовершеннолетний»,
    затем по числу жалоб, затем более старые."""
    for _ in range(CLAIM_ATTEMPTS):
        now = datetime.now(UTC)
        target_id = await session.scalar(
            select(Complaint.target_id)
            .join(Profile, Profile.user_id == Complaint.target_id)
            .where(_available(moderator_id, now))
            .group_by(Complaint.target_id)
            .order_by(
                func.bool_or(Profile.status == "auto_hidden").desc(),
                func.bool_or(Complaint.reason == "minor").desc(),
                # Жалобы «серийных» жалобщиков весят меньше: считаем только остальные
                func.count().filter(Complaint.reporter_id.not_in(_flagged_reporters())).desc(),
                func.count().desc(),
                func.min(Complaint.created_at),
            )
            .limit(1)
        )
        if target_id is None:
            return None
        claimed = await session.execute(
            update(Complaint)
            .where(Complaint.target_id == target_id, _available(moderator_id, now))
            .values(
                status="in_progress",
                assigned_to=moderator_id,
                assigned_until=now + timedelta(minutes=CLAIM_MINUTES),
            )
        )
        await session.commit()
        if claimed.rowcount:
            return int(target_id)
        # Анкету только что взял другой модератор: пробуем следующую
    return None


@dataclass
class ComplaintSummary:
    reasons: list[tuple[str, int]]  # (причина, число жалобщиков)
    comments: list[tuple[str, str]]  # (причина, комментарий)
    history: list[tuple[datetime, str, str | None]]  # (когда, действие, комментарий)
    total_before: int  # сколько жалоб на анкету было закрыто раньше


async def complaint_summary(session: AsyncSession, target_id: int) -> ComplaintSummary:
    open_filter = and_(
        Complaint.target_id == target_id, Complaint.status.in_(("new", "in_progress"))
    )
    reasons = (
        await session.execute(
            select(Complaint.reason, func.count(func.distinct(Complaint.reporter_id)))
            .where(open_filter)
            .group_by(Complaint.reason)
            .order_by(func.count().desc())
        )
    ).all()
    comments = (
        await session.execute(
            select(Complaint.reason, Complaint.comment)
            .where(open_filter, Complaint.comment.is_not(None))
            .order_by(Complaint.created_at)
            .limit(10)
        )
    ).all()
    history = (
        await session.execute(
            select(ModerationAction.created_at, ModerationAction.action, ModerationAction.comment)
            .where(ModerationAction.target_id == target_id)
            .order_by(ModerationAction.created_at.desc())
            .limit(5)
        )
    ).all()
    before = await session.scalar(
        select(func.count())
        .select_from(Complaint)
        .where(Complaint.target_id == target_id, Complaint.status.in_(("resolved_banned", "dismissed")))
    )
    return ComplaintSummary(
        reasons=[(r, int(c)) for r, c in reasons],
        comments=[(r, c) for r, c in comments],
        history=[(t, a, c) for t, a, c in history],
        total_before=int(before or 0),
    )


# --- решения ------------------------------------------------------------------------------------


async def _set_ban(session: AsyncSession, target_id: int) -> None:
    await session.execute(
        update(Profile)
        .where(Profile.user_id == target_id)
        .values(status="shadow_banned", needs_review=False)
    )


async def _check_target(session: AsyncSession, target_id: int) -> Profile:
    profile = await profiles_service.get_profile(session, target_id)
    user = await session.get(User, target_id)
    if profile is None or user is None:
        raise ModerationError("Анкета не найдена.")
    if user.role != Role.USER.value:
        # Сотрудников банить нельзя: роль сначала снимает админ
        raise ModerationError("Нельзя отправить в теневой бан модератора или админа.")
    return profile


async def decide_complaints(
    session: AsyncSession,
    actor_id: int,
    target_id: int,
    ban: bool,
    comment: str | None,
) -> bool:
    """Решение по всем открытым жалобам на анкету. False, если решать уже нечего."""
    if ban:
        await _check_target(session, target_id)
    now = datetime.now(UTC)
    closed = await session.execute(
        update(Complaint)
        .where(Complaint.target_id == target_id, Complaint.status.in_(("new", "in_progress")))
        .values(
            status="resolved_banned" if ban else "dismissed",
            decided_by=actor_id,
            decided_at=now,
            decision_comment=comment,
        )
        .returning(Complaint.id)
    )
    ids = [row[0] for row in closed.all()]
    if not ids:
        await session.rollback()
        return False

    if ban:
        await _set_ban(session, target_id)
    else:
        # «Ничего не делать» возвращает анкету, скрытую автоматически, в ленту
        await session.execute(
            update(Profile)
            .where(Profile.user_id == target_id, Profile.status == "auto_hidden")
            .values(status="active")
        )
    await log_action(
        session,
        actor_id,
        "shadow_ban" if ban else "dismiss_complaint",
        target_id,
        comment,
        complaint_id=min(ids),
    )
    await session.commit()
    return True


async def ban(session: AsyncSession, actor_id: int, target_id: int, comment: str | None = None) -> bool:
    """Ручной теневой бан. False, если анкета уже забанена."""
    profile = await _check_target(session, target_id)
    if profile.status == "shadow_banned":
        return False
    await _set_ban(session, target_id)
    await log_action(session, actor_id, "shadow_ban", target_id, comment)
    session.add(ProfileLog(user_id=target_id, event="profile_moderation", result="rejected", details=comment or "Отклонена модератором", snapshot=await build_profile_snapshot(session, target_id)))
    await session.commit()
    return True


async def unban(
    session: AsyncSession, redis: Redis, actor_id: int, target_id: int, comment: str | None = None
) -> bool:
    """Снимает теневой бан или автоскрытие. Анкета сразу возвращается в ленту."""
    profile = await profiles_service.get_profile(session, target_id)
    if profile is None or profile.status not in ("shadow_banned", "auto_hidden"):
        return False
    # У стёртой анкеты (после удаления владельцем) возвращать в ленту нечего
    restored = "active" if profile.age > 0 and profile.nickname else "deleted"
    values: dict = {"status": restored}
    if profile.approved_at is None and restored == "active":
        # Анкету забанили, пока она ждала проверки: после снятия бана она снова ждёт модератора
        values["needs_review"] = True
    await session.execute(update(Profile).where(Profile.user_id == target_id).values(**values))
    await log_action(session, actor_id, "shadow_unban", target_id, comment)
    await session.commit()
    await redis.delete(f"fakepause:{target_id}")
    return True


# --- проверка анкет -----------------------------------------------------------------------------


async def count_reviews(session: AsyncSession) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Profile)
            .where(Profile.needs_review.is_(True), Profile.status.in_(REVIEW_STATUSES), Profile.age > 0)
        )
        or 0
    )


async def next_review(session: AsyncSession, after_id: int = 0) -> int | None:
    """Следующая анкета на проверку после after_id; в конце списка возвращается к началу."""
    base = select(Profile.user_id).where(
        Profile.needs_review.is_(True), Profile.status.in_(REVIEW_STATUSES), Profile.age > 0
    )
    found = await session.scalar(base.where(Profile.user_id > after_id).order_by(Profile.user_id).limit(1))
    if found is None and after_id:
        found = await session.scalar(base.order_by(Profile.user_id).limit(1))
    return int(found) if found is not None else None


async def approve(session: AsyncSession, actor_id: int, target_id: int) -> bool:
    """Одобряет анкету. Если это первое одобрение, человеку уходит сообщение,
    что можно оценивать других (через outbox, в той же транзакции)."""
    before = await profiles_service.get_profile(session, target_id)
    first_time = before is not None and before.approved_at is None
    result = await session.execute(
        update(Profile)
        .where(Profile.user_id == target_id, Profile.needs_review.is_(True))
        .values(needs_review=False, approved_at=func.coalesce(Profile.approved_at, func.now()))
    )
    if not result.rowcount:
        await session.rollback()
        return False
    if first_time:
        session.add(Outbox(user_id=target_id, type="profile_approved", payload={}))
    await log_action(session, actor_id, "approve", target_id)
    session.add(ProfileLog(user_id=target_id, event="profile_moderation", result="approved", details="Одобрена модератором", snapshot=await build_profile_snapshot(session, target_id)))
    await session.commit()
    return True


# --- список забаненных и поиск ------------------------------------------------------------------


async def count_banned(session: AsyncSession) -> int:
    return int(
        await session.scalar(
            select(func.count()).select_from(Profile).where(Profile.status == "shadow_banned")
        )
        or 0
    )


async def list_banned(
    session: AsyncSession, page: int
) -> list[tuple[int, str, int, str | None]]:
    """Страница списка: (id, ник, возраст, юзернейм). У стёртых анкет ник пустой."""
    rows = (
        await session.execute(
            select(Profile.user_id, Profile.nickname, Profile.age, User.username)
            .join(User, User.id == Profile.user_id)
            .where(Profile.status == "shadow_banned")
            .order_by(Profile.updated_at.desc(), Profile.user_id)
            .limit(PAGE_SIZE)
            .offset(page * PAGE_SIZE)
        )
    ).all()
    return [(r.user_id, r.nickname, r.age, r.username) for r in rows]


async def find_user(session: AsyncSession, query: str) -> int | None:
    """Поиск по Telegram ID или @username (без учёта регистра)."""
    value = query.strip().lstrip("@").strip()
    if not value:
        return None
    if value.isdigit():
        found = await session.scalar(select(User.id).where(User.id == int(value)))
    else:
        found = await session.scalar(
            select(User.id).where(func.lower(User.username) == value.lower())
        )
    return int(found) if found is not None else None


async def person_info(session: AsyncSession, target_id: int) -> tuple[str, list[tuple[datetime, str, str | None]], bool]:
    """Роль, последние пять действий модерации и флажок «серийный жалобщик» (раздел 7.4 ТЗ)."""
    role = await session.scalar(select(User.role).where(User.id == target_id)) or Role.USER.value
    history = (
        await session.execute(
            select(ModerationAction.created_at, ModerationAction.action, ModerationAction.comment)
            .where(ModerationAction.target_id == target_id)
            .order_by(ModerationAction.created_at.desc())
            .limit(5)
        )
    ).all()
    return role, [(t, a, c) for t, a, c in history], await is_flagged_reporter(session, target_id)
