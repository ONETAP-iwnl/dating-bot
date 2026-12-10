"""Назначение и снятие модераторов (раздел 7.3 ТЗ). Без зависимостей от aiogram."""

from redis.asyncio import Redis
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.roles import Role
from app.models import Complaint, ModerationAction, User
from app.services import moderation as moderation_service
from app.services import users as users_service
from app.services.moderation import ModerationError

DECISION_ACTIONS = ("shadow_ban", "shadow_unban", "dismiss_complaint", "approve")


async def list_moderators(session: AsyncSession) -> list[tuple[int, str | None, int]]:
    """Модераторы с числом их решений: (id, юзернейм, решений)."""
    rows = (
        await session.execute(
            select(User.id, User.username, func.count(ModerationAction.id))
            .outerjoin(
                ModerationAction,
                (ModerationAction.actor_id == User.id) & ModerationAction.action.in_(DECISION_ACTIONS),
            )
            .where(User.role == Role.MODERATOR.value)
            .group_by(User.id, User.username)
            .order_by(User.id)
        )
    ).all()
    return [(r[0], r[1], int(r[2])) for r in rows]


async def add_moderator(session: AsyncSession, redis: Redis, actor_id: int, target_id: int) -> User:
    if target_id == actor_id:
        raise ModerationError("Роль нельзя назначить самому себе.")
    target = await session.get(User, target_id)
    if target is None:
        raise ModerationError("Пользователь не найден. Он должен хотя бы раз запустить бота.")
    if target.role == Role.ADMIN.value:
        raise ModerationError("Этот пользователь уже админ.")
    if target.role == Role.MODERATOR.value:
        raise ModerationError("Этот пользователь уже модератор.")
    target.role = Role.MODERATOR.value
    await moderation_service.log_action(session, actor_id, "add_moderator", target_id)
    await session.commit()
    await users_service.invalidate_role(redis, target_id)
    return target


async def remove_moderator(session: AsyncSession, redis: Redis, actor_id: int, target_id: int) -> User:
    target = await session.get(User, target_id)
    if target is None or target.role != Role.MODERATOR.value:
        raise ModerationError("Этот пользователь не модератор.")
    target.role = Role.USER.value
    # Закреплённые за ним жалобы возвращаются в очередь
    await session.execute(
        update(Complaint)
        .where(Complaint.assigned_to == target_id, Complaint.status == "in_progress")
        .values(status="new", assigned_to=None, assigned_until=None)
    )
    await moderation_service.log_action(session, actor_id, "remove_moderator", target_id)
    await session.commit()
    await users_service.invalidate_role(redis, target_id)
    return target
