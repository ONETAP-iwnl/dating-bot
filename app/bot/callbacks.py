"""Формат callback_data карточек (укладывается в 64 байта, раздел 10.3 ТЗ).

Режим (mode) говорит, откуда пришла карточка и что показывать после ответа:
  f — лента: после ответа показываем следующую анкету из ленты;
  i — список «Мне поставили оценки»: следующую необработанную входящую;
  n — присланное уведомление: просто убираем кнопки;
  m — карточка матча: кнопок оценки нет.

Без внешних зависимостей, чтобы проверять тестами.
"""

import re

RATE_PATTERN = r"^r:\d+:(?:10|[1-9]):[fin]$"
SKIP_PATTERN = r"^s:\d+:[fin]$"
NAV_PATTERN = r"^fp:\d+:\d+:[fin]$"
INCOMING_OPEN = "inc:open"

_RATE = re.compile(RATE_PATTERN)
_SKIP = re.compile(SKIP_PATTERN)
_NAV = re.compile(NAV_PATTERN)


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
