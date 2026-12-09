"""Причины жалоб и очистка комментария. Без зависимостей, чтобы проверять тестами."""

COMMENT_MAX = 300

# Код в callback_data -> причина в БД (callback_data ограничена 64 байтами)
REASON_CODES = {
    "sp": "spam",
    "fk": "fake",
    "ab": "abuse",
    "mi": "minor",
    "ot": "other",
}
REASON_TITLES = {
    "spam": "Спам или реклама",
    "fake": "Фейк или чужие фото",
    "abuse": "Оскорбительное содержимое",
    "minor": "Несовершеннолетний",
    "other": "Другое",
}


def clean_comment(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = " ".join(raw.split())[:COMMENT_MAX]
    return value or None
