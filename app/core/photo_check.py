"""Разбор ответа OpenAI omni-moderation. Без зависимостей, чтобы проверяться тестами."""

from dataclasses import dataclass
from typing import Any

CATEGORY_LABELS = {
    "sexual": "сексуальный контент",
    "sexual/minors": "сексуализация несовершеннолетних",
    "violence": "насилие",
    "violence/graphic": "жестокие сцены и кровь",
    "harassment": "травля",
    "harassment/threatening": "угрозы",
    "hate": "ненависть",
    "hate/threatening": "угрозы на почве ненависти",
    "illicit": "незаконный контент",
    "illicit/violent": "насильственный незаконный контент",
    "self-harm": "самоповреждение",
    "self-harm/intent": "намерение самоповреждения",
    "self-harm/instructions": "инструкции по самоповреждению",
}

@dataclass(frozen=True)
class PhotoModerationResult:
    manual_review: bool
    categories: tuple[str, ...]
    reason: str


def parse_moderation(data: dict[str, Any]) -> PhotoModerationResult:
    """Разбирает ответ /v1/moderations. Любой флаг означает ручную проверку."""
    result = data["results"][0]
    detected = tuple(
        CATEGORY_LABELS.get(name, name)
        for name, value in result.get("categories", {}).items()
        if value
    )
    if result.get("flagged") or detected:
        return PhotoModerationResult(
            True, detected, ", ".join(detected) or "Сработал флаг модерации"
        )
    return PhotoModerationResult(False, (), "Фото прошло автоматическую проверку")
