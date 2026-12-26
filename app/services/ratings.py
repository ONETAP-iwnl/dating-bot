"""Оценки, пропуски, матчи и постановка уведомлений (разделы 5.1–5.3 ТЗ).

Запись оценки, проверка матча и постановка уведомления в outbox выполняются в одной
транзакции: не бывает матча без уведомления и наоборот. Сервис не зависит от aiogram.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.feed_cycle import can_rerate
from app.core.rules import is_deliverable, is_match
from app.models import Interaction, Match, Outbox, User
from app.services import profiles as profiles_service

INCOMING_THROTTLE_SECONDS = 20  # окно «пачки» оценок; работает, только если включён дайджест

# Слияние быстрых оценок в один дайджест: счётчик растёт в уже ожидающей строке.
# Работает благодаря уникальному индексу uq_outbox_pending_digest (миграция 0002).
DIGEST_SQL = text(
    """
    INSERT INTO outbox (user_id, type, payload, send_after)
    VALUES (:user_id, 'digest', jsonb_build_object('count', 1), :send_after)
    ON CONFLICT (user_id) WHERE type = 'digest' AND status = 'pending'
    DO UPDATE SET payload = jsonb_build_object('count', (outbox.payload->>'count')::int + 1)
    """
)


@dataclass(frozen=True)
class RateResult:
    # rated — оценка записана; duplicate — уже оценивал или пропускал;
    # unavailable — анкета адресата недоступна; forbidden — оценивать сейчас нельзя;
    # unapproved — анкету самого оценивающего ещё не одобрили
    status: str
    matched: bool = False


async def _can_notify(session: AsyncSession, target_id: int, settings: dict[str, Any]) -> bool:
    """Адресат активен: не заблокировал бота и заходил в последние INACTIVE_DAYS дней."""
    user = await session.get(User, target_id)
    if user is None or user.is_blocked_bot:
        return False
    border = datetime.now(UTC) - timedelta(days=settings["INACTIVE_DAYS"])
    return user.last_active_at >= border


async def _enqueue_incoming(
    session: AsyncSession, viewer_id: int, target_id: int, score: int, settings: dict[str, Any]
) -> None:
    now = datetime.now(UTC)
    # Дайджест выключен (по умолчанию): каждая оценка уходит отдельным уведомлением сразу
    batching = settings["DIGEST_INTERVAL_MIN"] > 0
    recent = batching and await session.scalar(
        select(func.count())
        .select_from(Outbox)
        .where(
            Outbox.user_id == target_id,
            Outbox.type == "incoming_rating",
            Outbox.created_at > now - timedelta(seconds=INCOMING_THROTTLE_SECONDS),
        )
    )
    if not recent:
        session.add(
            Outbox(
                user_id=target_id,
                type="incoming_rating",
                payload={"from_id": viewer_id, "score": score},
            )
        )
        return
    # Оценки идут пачкой: вместо отдельных сообщений копим дайджест
    send_after = now + timedelta(minutes=settings["DIGEST_INTERVAL_MIN"])
    await session.execute(DIGEST_SQL, {"user_id": target_id, "send_after": send_after})


async def rate(
    session: AsyncSession,
    viewer_id: int,
    target_id: int,
    score: int,
    settings: dict[str, Any],
    message: str | None = None,
) -> RateResult:
    if viewer_id == target_id or not 1 <= score <= 10:
        return RateResult("unavailable")

    viewer = await profiles_service.get_profile(session, viewer_id)
    target = await profiles_service.get_profile(session, target_id)
    if not profiles_service.is_ready(viewer) or viewer.status in ("paused", "deleted", "draft"):
        return RateResult("forbidden")
    if not profiles_service.is_approved(viewer):
        return RateResult("unapproved")
    # Анкета адресата ушла на паузу, удалена или скрыта: оценка молча отбрасывается
    if not profiles_service.is_ready(target) or target.status != "active":
        return RateResult("unavailable")

    # Оценки из теневого бана сохраняются, но никому не доставляются и матчей не создают
    muted = viewer.status in profiles_service.HIDDEN_BY_MODERATION

    old_score: int | None = None
    inserted = await session.execute(
        insert(Interaction)
        .values(
            viewer_id=viewer_id,
            target_id=target_id,
            kind="rate",
            score=score,
            muted=muted,
            message=message,
        )
        .on_conflict_do_nothing(index_elements=["viewer_id", "target_id"])
        .returning(Interaction.id)
    )
    if inserted.scalar_one_or_none() is None:
        # Запись уже есть. Если это оценка прошлого круга (до отката ленты), оценку можно
        # поставить заново; иначе это двойное нажатие или жалоба
        previous = (
            await session.execute(
                select(Interaction.kind, Interaction.score, Interaction.created_at).where(
                    Interaction.viewer_id == viewer_id, Interaction.target_id == target_id
                )
            )
        ).first()
        reset_at = viewer.feed_reset_at
        if previous is None or not can_rerate(previous.kind, previous.created_at, reset_at):
            await session.rollback()
            return RateResult("duplicate")
        # Условие по дате защищает от двойного нажатия: вторая попытка уже не подойдёт
        updated = await session.execute(
            update(Interaction)
            .where(
                Interaction.viewer_id == viewer_id,
                Interaction.target_id == target_id,
                Interaction.kind == "rate",
                Interaction.created_at <= reset_at,
            )
            .values(
                score=score,
                muted=muted,
                message=message,
                created_at=func.now(),
                # Тот же балл: адресат уже видел эту оценку, в список заново не возвращаем
                seen_at=case((Interaction.score != score, None), else_=Interaction.seen_at),
                delivered_at=None,
            )
            .returning(Interaction.id)
        )
        if updated.scalar_one_or_none() is None:
            await session.rollback()
            return RateResult("duplicate")
        old_score = previous.score

    matched = False
    if not muted:
        threshold = settings["MATCH_THRESHOLD"]
        if score >= threshold:
            reverse = await session.scalar(
                select(Interaction.score).where(
                    Interaction.viewer_id == target_id,
                    Interaction.target_id == viewer_id,
                    Interaction.kind == "rate",
                    Interaction.muted.is_(False),
                )
            )
            if is_match(score, reverse, threshold):
                low, high = sorted((viewer_id, target_id))
                created = await session.execute(
                    insert(Match)
                    .values(user_a=low, user_b=high)
                    .on_conflict_do_nothing()
                    .returning(Match.user_a)
                )
                matched = created.first() is not None

        if matched:
            # Обоим уходит сообщение о взаимной симпатии, отдельное «тебя оценили» не нужно
            session.add(Outbox(user_id=viewer_id, type="match", payload={"other_id": target_id}))
            session.add(Outbox(user_id=target_id, type="match", payload={"other_id": viewer_id}))
        elif (
            # Повторная оценка тем же баллом адресату не интересна
            old_score != score
            and is_deliverable(score, settings["NOTIFY_MIN_SCORE"], muted)
            and await _can_notify(session, target_id, settings)
        ):
            await _enqueue_incoming(session, viewer_id, target_id, score, settings)

    await session.commit()
    return RateResult("rated", matched=matched)


async def skip(session: AsyncSession, viewer_id: int, target_id: int) -> bool:
    """Пропуск без оценки. Возвращает False, если запись уже была."""
    if viewer_id == target_id:
        return False
    result = await session.execute(
        insert(Interaction)
        .values(viewer_id=viewer_id, target_id=target_id, kind="skip", score=None)
        .on_conflict_do_nothing(index_elements=["viewer_id", "target_id"])
        .returning(Interaction.id)
    )
    created = result.scalar_one_or_none() is not None
    await session.commit()
    return created


async def received_stats(session: AsyncSession, user_id: int) -> tuple[int, float | None]:
    """Сколько раз оценили анкету и средний балл. Оценки из теневого бана не считаются."""
    row = (
        await session.execute(
            select(func.count(), func.avg(Interaction.score)).where(
                Interaction.target_id == user_id,
                Interaction.kind == "rate",
                Interaction.muted.is_(False),
            )
        )
    ).one()
    return int(row[0]), (float(row[1]) if row[1] is not None else None)
