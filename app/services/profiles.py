"""Анкеты: создание, правка, пауза, удаление. Без зависимостей от aiogram."""

from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import case, delete, func, or_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Interaction, Match, Profile
from app.services import photos as photos_service
from app.services.validation import normalize_group
from app.storage.base import PhotoStorage

# Эти статусы выставляет модерация. Пользователь не должен их менять и не должен о них знать
HIDDEN_BY_MODERATION = ("shadow_banned", "auto_hidden")
GENDER_CHANGE_DAYS = 30


class ProfileError(Exception):
    """Текст ошибки показывается пользователю как есть."""


async def get_profile(session: AsyncSession, user_id: int) -> Profile | None:
    return await session.get(Profile, user_id, populate_existing=True)


def is_ready(profile: Profile | None) -> bool:
    """Анкета заполнена и существует. Стёртая анкета с сохранённым статусом бана не в счёт."""
    return (
        profile is not None
        and profile.status not in ("draft", "deleted")
        and profile.age > 0
        and bool(profile.nickname)
    )


def is_approved(profile: Profile | None) -> bool:
    """Анкету одобрили (модератор или автомодерация): только тогда можно оценивать других."""
    return is_ready(profile) and profile is not None and profile.approved_at is not None


async def finalize_registration(
    session: AsyncSession,
    user_id: int,
    *,
    gender: str,
    looking_for: str,
    nickname: str,
    age: int,
    group: str,
    description: str | None,
    needs_review: bool = True,
) -> Profile:
    """Создаёт анкету или перезаписывает стёртую. Статус бана при этом сохраняется,
    чтобы удаление анкеты и повторная регистрация не снимали теневой бан."""
    fields: dict[str, Any] = {
        "gender": gender,
        "looking_for": looking_for,
        "nickname": nickname,
        "age": age,
        "group_name": group,
        "group_norm": normalize_group(group),
        "description": description,
        "needs_review": needs_review,
        # Автомодерация пропустила фото: анкета одобрена сразу. Иначе ждёт модератора.
        "approved_at": None if needs_review else func.now(),
        "views_count": 0,
    }
    keep_moderation_status = case(
        (Profile.status.in_(HIDDEN_BY_MODERATION), Profile.status), else_="active"
    )
    stmt = (
        insert(Profile)
        .values(user_id=user_id, status="active", **fields)
        .on_conflict_do_update(
            index_elements=["user_id"], set_={**fields, "status": keep_moderation_status}
        )
    )
    await session.execute(stmt)
    await session.commit()
    profile = await get_profile(session, user_id)
    assert profile is not None
    return profile


async def update_profile(session: AsyncSession, user_id: int, **fields: Any) -> None:
    if "group_name" in fields:
        fields["group_norm"] = normalize_group(fields["group_name"])
    await session.execute(update(Profile).where(Profile.user_id == user_id).values(**fields))
    await session.commit()


async def mark_for_review(session: AsyncSession, user_id: int) -> None:
    """Правка анкеты попадает в очередь проверки модератора (раздел 6.3 ТЗ)."""
    await update_profile(session, user_id, needs_review=True)


async def change_gender(session: AsyncSession, user_id: int, new_gender: str) -> bool:
    """Смена пола не чаще раза в 30 дней. Возвращает False, если пол не изменился."""
    profile = await get_profile(session, user_id)
    if profile is None or profile.gender == new_gender:
        return False
    changed_at = profile.gender_changed_at
    if changed_at and datetime.now(UTC) - changed_at < timedelta(days=GENDER_CHANGE_DAYS):
        days_left = GENDER_CHANGE_DAYS - (datetime.now(UTC) - changed_at).days
        raise ProfileError(f"Пол можно менять раз в {GENDER_CHANGE_DAYS} дней. Попробуй через {days_left} дн.")
    await update_profile(
        session, user_id, gender=new_gender, gender_changed_at=datetime.now(UTC), needs_review=True
    )
    return True


def _fake_pause_key(user_id: int) -> str:
    return f"fakepause:{user_id}"


async def effective_status(profile: Profile, redis: Redis) -> str:
    """Статус, который видит сам пользователь: active или paused.

    Забаненному анкета «на паузе» или «активна» показывается по его собственным
    действиям, а реальный статус не раскрывается."""
    if profile.status in HIDDEN_BY_MODERATION:
        return "paused" if await redis.get(_fake_pause_key(profile.user_id)) else "active"
    return profile.status


async def toggle_pause(session: AsyncSession, redis: Redis, user_id: int) -> bool:
    """Скрывает анкету или возвращает её в ленту. Возвращает True, если теперь на паузе."""
    profile = await get_profile(session, user_id)
    if not is_ready(profile):
        raise ProfileError("Сначала создай анкету: /start")
    if profile.status in HIDDEN_BY_MODERATION:
        # Реальный статус не трогаем: бан не должен сниматься паузой
        key = _fake_pause_key(user_id)
        if await redis.get(key):
            await redis.delete(key)
            return False
        await redis.set(key, 1)
        return True
    new_status = "paused" if profile.status == "active" else "active"
    await update_profile(session, user_id, status=new_status)
    return new_status == "paused"


async def delete_profile(
    session: AsyncSession, redis: Redis, storage: PhotoStorage, user_id: int
) -> None:
    """Стирает личные данные: фото, ник, описание, оценки и матчи (раздел 9 ТЗ).

    Жалобы и журнал модерации остаются. Строка анкеты остаётся обезличенной, чтобы
    не потерять статус теневого бана."""
    profile = await get_profile(session, user_id)
    if profile is None:
        return
    await photos_service.wipe_user_photos(session, storage, user_id)
    await session.execute(
        delete(Interaction).where(
            or_(Interaction.viewer_id == user_id, Interaction.target_id == user_id)
        )
    )
    await session.execute(
        delete(Match).where(or_(Match.user_a == user_id, Match.user_b == user_id))
    )
    new_status = profile.status if profile.status in HIDDEN_BY_MODERATION else "deleted"
    await session.execute(
        update(Profile)
        .where(Profile.user_id == user_id)
        .values(
            nickname="",
            age=0,
            group_name="",
            group_norm="",
            description=None,
            needs_review=False,
            views_count=0,
            status=new_status,
        )
    )
    await session.commit()
    await redis.delete(_fake_pause_key(user_id))
