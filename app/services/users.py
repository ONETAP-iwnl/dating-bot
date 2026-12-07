"""Пользователи и роли. Без зависимостей от aiogram."""

from datetime import UTC, date, datetime

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.roles import Role
from app.models import User, UserActivity

ROLE_CACHE_TTL = 60


def _role_key(user_id: int) -> str:
    return f"role:{user_id}"


async def touch_user(session: AsyncSession, user_id: int, username: str | None) -> str:
    """Создаёт пользователя или обновляет юзернейм и время активности. Возвращает роль.

    Заодно пишет строку активности за сегодня (основа для DAU, WAU, MAU) и снимает
    пометку «заблокировал бота»: раз пишет — значит, бот доступен.
    """
    now = datetime.now(UTC)
    stmt = (
        insert(User)
        .values(id=user_id, username=username, last_active_at=now)
        .on_conflict_do_update(
            index_elements=["id"],
            set_={"username": username, "last_active_at": now, "is_blocked_bot": False},
        )
        .returning(User.role)
    )
    role = (await session.execute(stmt)).scalar_one()
    activity = (
        insert(UserActivity)
        .values(user_id=user_id, date=date.today(), actions=1)
        .on_conflict_do_update(
            index_elements=["user_id", "date"], set_={"actions": UserActivity.actions + 1}
        )
    )
    await session.execute(activity)
    await session.commit()
    return role


async def get_role(session: AsyncSession, redis: Redis, user_id: int) -> str:
    """Роль с кэшем в Redis на 60 секунд (раздел 3 ТЗ)."""
    cached = await redis.get(_role_key(user_id))
    if cached:
        return cached.decode() if isinstance(cached, bytes) else cached
    role = (await session.execute(select(User.role).where(User.id == user_id))).scalar_one_or_none()
    role = role or Role.USER.value
    await redis.set(_role_key(user_id), role, ex=ROLE_CACHE_TTL)
    return role


async def invalidate_role(redis: Redis, user_id: int) -> None:
    await redis.delete(_role_key(user_id))


async def bootstrap_admins(session: AsyncSession, redis: Redis, admin_ids: list[int]) -> None:
    """Создаёт первых админов из переменной окружения ADMIN_IDS при старте бота."""
    for user_id in admin_ids:
        stmt = (
            insert(User)
            .values(id=user_id, role=Role.ADMIN.value)
            .on_conflict_do_update(index_elements=["id"], set_={"role": Role.ADMIN.value})
        )
        await session.execute(stmt)
        await invalidate_role(redis, user_id)
    await session.commit()
