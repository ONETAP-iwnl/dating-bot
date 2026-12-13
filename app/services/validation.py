"""Проверка полей анкеты (раздел 4.1 ТЗ). Без внешних зависимостей."""

import re

NICK_MIN, NICK_MAX = 2, 32
GROUP_MIN, GROUP_MAX = 1, 32
MAX_AGE = 99

# Ссылки и упоминания в нике, группе и описании запрещены (раздел 11.1 ТЗ)
LINK_RE = re.compile(
    r"(https?://|www\.|(?:t|telegram)\.me\b|"
    r"\b[a-z0-9-]+\.(?:com|ru|org|net|me|io|su|рф|info|biz|xyz|ly|cc|tk)\b)",
    re.IGNORECASE,
)
MENTION_RE = re.compile(r"@\w")
# Ник: буквы, цифры, пробел, подчёркивание, дефис, точка. Никаких < > & и прочего
NICK_RE = re.compile(r"^[\w .\-]+$")
GROUP_RE = re.compile(r"^[\w .\-/№()]+$")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ValidationError(ValueError):
    """Текст ошибки показывается пользователю как есть."""


def _one_line(raw: str) -> str:
    return " ".join(raw.split())


def _no_links(value: str, field: str) -> None:
    if LINK_RE.search(value):
        raise ValidationError(f"В поле «{field}» нельзя оставлять ссылки.")
    if MENTION_RE.search(value):
        raise ValidationError(f"В поле «{field}» нельзя использовать @упоминания.")


def validate_nickname(raw: str) -> str:
    value = _one_line(raw)
    if not NICK_MIN <= len(value) <= NICK_MAX:
        raise ValidationError(f"Ник должен быть от {NICK_MIN} до {NICK_MAX} символов.")
    _no_links(value, "ник")
    if not NICK_RE.match(value):
        raise ValidationError("В нике можно использовать буквы, цифры, пробел, точку, дефис и _.")
    return value


def validate_age(raw: str, min_age: int) -> int:
    value = raw.strip()
    if not value.isdecimal() or len(value) > 3:
        raise ValidationError(f"Возраст должен быть числом от {min_age} до {MAX_AGE}.")
    age = int(value)
    if not min_age <= age <= MAX_AGE:
        raise ValidationError(f"Возраст должен быть числом от {min_age} до {MAX_AGE}.")
    return age


def validate_group(raw: str) -> str:
    value = _one_line(raw)
    if not GROUP_MIN <= len(value) <= GROUP_MAX:
        raise ValidationError(f"Группа — от {GROUP_MIN} до {GROUP_MAX} символов.")
    _no_links(value, "группа")
    if not GROUP_RE.match(value):
        raise ValidationError("В названии группы допустимы буквы, цифры, пробел и символы . - / № ( )")
    return value


def validate_description(raw: str, max_len: int) -> str:
    # Переносы строк сохраняем, но не больше одной пустой строки подряд
    value = re.sub(r"\n{3,}", "\n\n", raw.replace("\r\n", "\n")).strip()
    if not value:
        raise ValidationError("Описание не может быть пустым. Можно нажать «Пропустить».")
    if len(value) > max_len:
        raise ValidationError(f"Описание слишком длинное: {len(value)} из {max_len} символов.")
    if CONTROL_RE.search(value):
        raise ValidationError("В описании есть недопустимые символы.")
    _no_links(value, "описание")
    return value


def validate_message(raw: str, max_len: int) -> str:
    """Сообщение, которое прикрепляют к оценке: как описание, но с понятными ошибками."""
    value = re.sub(r"\n{3,}", "\n\n", raw.replace("\r\n", "\n")).strip()
    if not value:
        raise ValidationError("Сообщение не может быть пустым.")
    if len(value) > max_len:
        raise ValidationError(f"Сообщение слишком длинное: {len(value)} из {max_len} символов.")
    if CONTROL_RE.search(value):
        raise ValidationError("В сообщении есть недопустимые символы.")
    _no_links(value, "сообщение")
    return value


def normalize_group(value: str) -> str:
    """Группа без регистра и лишних пробелов: по ней сравнивают группы в ленте."""
    return _one_line(value).casefold()
