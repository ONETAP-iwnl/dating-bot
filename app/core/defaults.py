"""Настройки по умолчанию (таблица раздела 5.5 ТЗ).

Значения хранятся в таблице `settings` и меняются админом без деплоя.
Здесь описаны ключи, значения по умолчанию и допустимые диапазоны.
Модуль без внешних зависимостей.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SettingSpec:
    default: Any
    title: str
    min: int | None = None
    max: int | None = None

    def validate(self, value: Any) -> Any:
        """Приводит значение к типу по умолчанию и проверяет диапазон."""
        if isinstance(self.default, bool):
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value.lower() in {"true", "false", "1", "0"}:
                return value.lower() in {"true", "1"}
            raise ValueError("ожидается true или false")
        if isinstance(self.default, int):
            try:
                number = int(value)
            except (TypeError, ValueError):
                raise ValueError("ожидается целое число") from None
            if self.min is not None and number < self.min:
                raise ValueError(f"не меньше {self.min}")
            if self.max is not None and number > self.max:
                raise ValueError(f"не больше {self.max}")
            return number
        return value


SETTINGS: dict[str, SettingSpec] = {
    "MATCH_THRESHOLD": SettingSpec(6, "Порог баллов для матча", 1, 10),
    "NOTIFY_MIN_SCORE": SettingSpec(6, "Минимальный балл, о котором сообщаем адресату", 1, 10),
    "INCOMING_MIN_SCORE": SettingSpec(
        1, "С какого балла оценка попадает в «Мне поставили оценки»", 1, 10
    ),
    "REVEAL_USERNAME_ON_INCOMING": SettingSpec(
        True, "Показывать юзернейм во входящей оценке"
    ),
    "SKIP_RETURN_DAYS": SettingSpec(30, "Через сколько дней пропущенная анкета возвращается", 1, 365),
    "INACTIVE_DAYS": SettingSpec(30, "Сколько дней неактивные анкеты показываются в ленте", 1, 365),
    "MIN_AGE": SettingSpec(18, "Минимальный возраст", 16, 99),
    "MAX_PHOTOS": SettingSpec(3, "Максимум фото в анкете", 1, 10),
    "DESCRIPTION_MAX": SettingSpec(500, "Максимум символов в описании", 50, 1000),
    "AD_FILTER_ENABLED": SettingSpec(
        True, "Отправлять анкеты с рекламой в тексте на проверку модератору"
    ),
    "PHOTO_SCAN_ENABLED": SettingSpec(
        True, "Искать QR-коды и рекламный текст на фото (локально, бесплатно)"
    ),
    "PREMODERATION": SettingSpec(
        False, "Показывать новые анкеты только после одобрения модератором"
    ),
    "DIGEST_INTERVAL_MIN": SettingSpec(
        0, "Период дайджеста входящих оценок, минуты (0 — выключен, каждая оценка приходит сразу)", 0, 1440
    ),
    "FEED_RESET_HOURS": SettingSpec(
        8, "Через сколько часов после конца ленты анкеты открываются снова", 1, 168
    ),
    "COMPLAINTS_DAILY_LIMIT": SettingSpec(10, "Жалоб в сутки от одного пользователя", 1, 100),
    "EDITS_DAILY_LIMIT": SettingSpec(10, "Правок текстовых полей анкеты в сутки", 1, 100),
    "AUTO_HIDE_COMPLAINTS": SettingSpec(
        5, "Сколько разных жалобщиков скрывают анкету до решения модератора (0 — выключено)", 0, 100
    ),
}


def defaults() -> dict[str, Any]:
    return {key: spec.default for key, spec in SETTINGS.items()}
