"""Формат callback_data карточек (укладывается в 64 байта, раздел 10.3 ТЗ).

Режим (mode) говорит, откуда пришла карточка и что показывать после ответа:
  f — лента: после ответа показываем следующую анкету из ленты;
  i — список «Мне поставили оценки»: следующую необработанную входящую;
  n — присланное уведомление: просто убираем кнопки;
  m — карточка матча: кнопок оценки нет, только листание фото.

Жалоба: c:{id}:{mode} — «Жалоба» под карточкой; cr:{id}:{код причины}:{mode} — выбор причины;
cx — отмена. Модерация (mc, mr, mb, md) описана в routers/moderator/.

Кнопки в уведомлениях открывают карточку отдельным сообщением:
  ov:{id}:n — «Посмотреть, кто это» (кто-то поставил оценку);
  ov:{id}:m — «Посмотреть» (взаимная симпатия);
  mt:{id}   — анкета из списка «Взаимные».

Без внешних зависимостей, чтобы проверять тестами.
"""

import re

RATE_PATTERN = r"^r:\d+:(?:10|[1-9]):[fin]$"
SKIP_PATTERN = r"^s:\d+:[fin]$"
COMPLAINT_PATTERN = r"^c:\d+:[finm]$"
REASON_PATTERN = r"^cr:\d+:(?:sp|fk|ab|mi|ot):[finm]$"
CANCEL_COMPLAINT = "cx"
NAV_PATTERN = r"^fp:\d+:\d+:[finm]$"
OPEN_PATTERN = r"^ov:\d+:[nm]$"
MATCH_PATTERN = r"^mt:\d+$"
INCOMING_OPEN = "inc:open"

_RATE = re.compile(RATE_PATTERN)
_SKIP = re.compile(SKIP_PATTERN)
_NAV = re.compile(NAV_PATTERN)
_COMPLAINT = re.compile(COMPLAINT_PATTERN)
_REASON = re.compile(REASON_PATTERN)
_OPEN = re.compile(OPEN_PATTERN)
_MATCH = re.compile(MATCH_PATTERN)


def rate_data(target_id: int, score: int, mode: str) -> str:
    return f"r:{target_id}:{score}:{mode}"


def skip_data(target_id: int, mode: str) -> str:
    return f"s:{target_id}:{mode}"


def nav_data(target_id: int, index: int, mode: str) -> str:
    return f"fp:{target_id}:{index}:{mode}"


def parse_rate(data: str | None) -> tuple[int, int, str] | None:
    """-> (target_id, score, mode) или None, если строка не подходит."""
    if not data or not _RATE.match(data):
        return None
    _, target, score, mode = data.split(":")
    return int(target), int(score), mode


def parse_skip(data: str | None) -> tuple[int, str] | None:
    if not data or not _SKIP.match(data):
        return None
    _, target, mode = data.split(":")
    return int(target), mode


def parse_nav(data: str | None) -> tuple[int, int, str] | None:
    if not data or not _NAV.match(data):
        return None
    _, target, index, mode = data.split(":")
    return int(target), int(index), mode


def open_data(target_id: int, mode: str) -> str:
    return f"ov:{target_id}:{mode}"


def match_data(target_id: int) -> str:
    return f"mt:{target_id}"


def parse_open(data: str | None) -> tuple[int, str] | None:
    if not data or not _OPEN.match(data):
        return None
    _, target, mode = data.split(":")
    return int(target), mode


def parse_match(data: str | None) -> int | None:
    if not data or not _MATCH.match(data):
        return None
    return int(data.split(":")[1])


def complaint_data(target_id: int, mode: str) -> str:
    return f"c:{target_id}:{mode}"


def reason_data(target_id: int, code: str, mode: str) -> str:
    return f"cr:{target_id}:{code}:{mode}"


def parse_complaint(data: str | None) -> tuple[int, str] | None:
    if not data or not _COMPLAINT.match(data):
        return None
    _, target, mode = data.split(":")
    return int(target), mode


def parse_reason(data: str | None) -> tuple[int, str, str] | None:
    """-> (target_id, код причины, mode)."""
    if not data or not _REASON.match(data):
        return None
    _, target, code, mode = data.split(":")
    return int(target), code, mode
