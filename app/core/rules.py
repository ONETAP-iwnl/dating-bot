"""Правила оценок и матчей (раздел 5 ТЗ). Чистые функции, без внешних зависимостей."""


def is_match(score_a: int | None, score_b: int | None, threshold: int) -> bool:
    """Матч, если обе оценки существуют и не ниже порога."""
    return score_a is not None and score_b is not None and score_a >= threshold and score_b >= threshold


def is_deliverable(score: int, notify_min_score: int, muted: bool) -> bool:
    """Оценка доходит до адресата: не из теневого бана и не ниже настроенного минимума."""
    return not muted and score >= notify_min_score
