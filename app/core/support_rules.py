"""Правила Тех. поддержки (тикеты). Чистые функции, без внешних зависимостей.

Статусы обращения:
  open     — ждёт ответа сотрудника (новое или человек дописал);
  answered — сотрудник ответил, ждём человека;
  closed   — закрыто (человеком или сотрудником), писать в него больше нельзя.
"""

import html
from collections.abc import Sequence

MAX_LENGTH = 1000  # символов в одном сообщении
MAX_ACTIVE = 3  # одновременно незакрытых обращений у одного человека
SUBJECT_MAX = 60
THREAD_LIMIT = 3500  # символов переписки в одном сообщении Telegram (лимит 4096)

STATUSES = ("open", "answered", "closed")

# Название статуса глазами человека и глазами сотрудника
USER_STATUS = {"open": "⏳ ждёт ответа", "answered": "💬 есть ответ", "closed": "✅ закрыто"}
STAFF_STATUS = {"open": "🆕 ждёт ответа", "answered": "💬 ждёт человека", "closed": "✅ закрыто"}


class SupportTextError(ValueError):
    """Текст ошибки показывается человеку как есть."""


def clean_text(raw: str, limit: int = MAX_LENGTH) -> str:
    value = raw.replace("\r\n", "\n")
    value = "\n".join(line.rstrip() for line in value.split("\n")).strip()
    if not value:
        raise SupportTextError("Сообщение не может быть пустым.")
    if len(value) > limit:
        raise SupportTextError(f"Слишком длинное сообщение: {len(value)} из {limit} символов.")
    return value


def make_subject(text: str) -> str:
    """Короткая тема обращения из первой строки сообщения."""
    first = " ".join(text.split())
    return first if len(first) <= SUBJECT_MAX else first[: SUBJECT_MAX - 1].rstrip() + "…"


def can_user_write(status: str) -> bool:
    return status != "closed"


def status_after_user_message(status: str) -> str:
    """Человек написал: обращение снова ждёт сотрудника."""
    return "open" if status != "closed" else "closed"


def status_after_staff_message(status: str) -> str:
    """Сотрудник ответил: теперь ждём человека."""
    return "answered" if status != "closed" else "closed"


def should_notify_staff(previous_status: str) -> bool:
    """Сотрудникам пишем о новом обращении и о ответе на их ответ, но не о каждой
    дописке в уже ожидающем ответа обращении."""
    return previous_status != "open"


def _clip(text: str, max_escaped: int) -> str:
    """Экранирует текст для HTML, обрезая его так, чтобы результат не превысил max_escaped."""
    if len(html.escape(text, quote=False)) <= max_escaped:
        return html.escape(text, quote=False)
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if len(html.escape(text[:mid], quote=False)) + 1 <= max_escaped:
            low = mid
        else:
            high = mid - 1
    return html.escape(text[:low].rstrip(), quote=False) + "…"


def format_thread(
    ticket_id: int,
    status_label: str,
    subject: str,
    messages: Sequence[tuple[bool, str]],
    viewer_is_staff: bool,
    limit: int = THREAD_LIMIT,
) -> str:
    """Переписка по обращению (HTML). messages: (написал сотрудник?, текст), старые первыми.

    Если не помещается в лимит, отбрасываются самые старые сообщения."""
    head = f"🛟 <b>Обращение №{ticket_id}</b> · {status_label}\n<i>{html.escape(subject, quote=False)}</i>"

    def label(is_staff: bool) -> str:
        if viewer_is_staff:
            return "🛡 Поддержка" if is_staff else "👤 Человек"
        return "🛡 Поддержка" if is_staff else "Вы"

    blocks = [f"<b>{label(is_staff)}:</b>\n{_clip(text, limit // 2)}" for is_staff, text in messages]
    shown: list[str] = []
    used = len(head)
    for block in reversed(blocks):
        if used + len(block) + 2 > limit:
            break
        shown.append(block)
        used += len(block) + 2
    skipped = len(blocks) - len(shown)
    parts = [head]
    if skipped:
        parts.append(f"<i>… ещё сообщений выше: {skipped}</i>")
    parts.extend(reversed(shown))
    return "\n\n".join(parts)
