"""Круги ленты: когда анкеты снова становятся доступны. Чистые функции, без зависимостей.

Человек листает ленту до конца. С этого момента (feed_exhausted_at) идёт отсчёт
FEED_RESET_HOURS часов. Когда время вышло, воркер делает «откат»: feed_reset_at = сейчас.
Оценки старше feed_reset_at больше не прячут анкету, и её можно оценить заново.
В ленте сначала идут анкеты, которых человек ещё не видел, потом остальные.
"""

from datetime import datetime, timedelta


def is_due(exhausted_at: datetime | None, now: datetime, hours: int) -> bool:
    """Пора ли делать откат для человека, у которого лента закончилась в exhausted_at."""
    return exhausted_at is not None and exhausted_at + timedelta(hours=hours) <= now


def remaining(exhausted_at: datetime, now: datetime, hours: int) -> timedelta:
    """Сколько осталось до отката (не меньше нуля)."""
    left = exhausted_at + timedelta(hours=hours) - now
    return left if left > timedelta(0) else timedelta(0)


def format_wait(delta: timedelta) -> str:
    """«5 ч 20 мин», «40 мин», «меньше минуты». Округляем вверх до минуты."""
    minutes = -(-int(delta.total_seconds()) // 60)
    if minutes <= 0:
        return "меньше минуты"
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} ч {rest} мин"
    if hours:
        return f"{hours} ч"
    return f"{rest} мин"


def can_rerate(kind: str, created_at: datetime, reset_at: datetime | None) -> bool:
    """Оценку можно поставить заново, только если она из прошлого круга (до отката)."""
    return kind == "rate" and reset_at is not None and created_at <= reset_at
