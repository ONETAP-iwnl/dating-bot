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

Сообщение вместе с оценкой: w:{id}:{mode} — «💌 Написать», wx — отмена.
Листание входящих оценок: iw:{id}:{p|n} — предыдущая / следующая относительно анкеты {id}.
Сообщение от модератора: sm:{id} — «Прочитать».

Тех. поддержка, человек: sp:new — новое обращение, sp:list — мои обращения, sp:x — отмена ввода,
tk:{id} — открыть обращение, tr:{id} — дописать, tc:{id} — закрыть.
Тех. поддержка, сотрудник: sq:{o|a}:{страница} — очередь (ждут ответа / отвечено),
sv:{id} — открыть, sr:{id} — ответить, sr:x — отмена ввода, sx:{id} — закрыть.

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
WRITE_PATTERN = r"^w:\d+:[fin]$"
WRITE_CANCEL = "wx"
PAGER_PATTERN = r"^iw:\d+:[pn]$"
STAFF_READ_PATTERN = r"^sm:\d+$"
TICKET_OPEN_PATTERN = r"^tk:\d+$"
TICKET_REPLY_PATTERN = r"^tr:\d+$"
TICKET_CLOSE_PATTERN = r"^tc:\d+$"
QUEUE_PATTERN = r"^sq:[oa]:\d{1,4}$"
STAFF_OPEN_PATTERN = r"^sv:\d+$"
STAFF_REPLY_PATTERN = r"^sr:\d+$"
STAFF_CLOSE_PATTERN = r"^sx:\d+$"
SUPPORT_NEW = "sp:new"
SUPPORT_LIST = "sp:list"
SUPPORT_CANCEL = "sp:x"
STAFF_REPLY_CANCEL = "sr:x"

_RATE = re.compile(RATE_PATTERN)
_SKIP = re.compile(SKIP_PATTERN)
_NAV = re.compile(NAV_PATTERN)
_COMPLAINT = re.compile(COMPLAINT_PATTERN)
_REASON = re.compile(REASON_PATTERN)
_OPEN = re.compile(OPEN_PATTERN)
_MATCH = re.compile(MATCH_PATTERN)
_WRITE = re.compile(WRITE_PATTERN)
_PAGER = re.compile(PAGER_PATTERN)
_STAFF_READ = re.compile(STAFF_READ_PATTERN)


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


def write_data(target_id: int, mode: str) -> str:
    return f"w:{target_id}:{mode}"


def parse_write(data: str | None) -> tuple[int, str] | None:
    if not data or not _WRITE.match(data):
        return None
    _, target, mode = data.split(":")
    return int(target), mode


def pager_data(target_id: int, direction: str) -> str:
    """direction: p — назад, n — вперёд."""
    return f"iw:{target_id}:{direction}"


def parse_pager(data: str | None) -> tuple[int, str] | None:
    if not data or not _PAGER.match(data):
        return None
    _, target, direction = data.split(":")
    return int(target), direction


def staff_read_data(message_id: int) -> str:
    return f"sm:{message_id}"


def parse_staff_read(data: str | None) -> int | None:
    if not data or not _STAFF_READ.match(data):
        return None
    return int(data.split(":")[1])


def _id_after_prefix(data: str | None, pattern: str) -> int | None:
    if not data or not re.match(pattern, data):
        return None
    return int(data.split(":")[1])


def ticket_open_data(ticket_id: int) -> str:
    return f"tk:{ticket_id}"


def ticket_reply_data(ticket_id: int) -> str:
    return f"tr:{ticket_id}"


def ticket_close_data(ticket_id: int) -> str:
    return f"tc:{ticket_id}"


def parse_ticket_open(data: str | None) -> int | None:
    return _id_after_prefix(data, TICKET_OPEN_PATTERN)


def parse_ticket_reply(data: str | None) -> int | None:
    return _id_after_prefix(data, TICKET_REPLY_PATTERN)


def parse_ticket_close(data: str | None) -> int | None:
    return _id_after_prefix(data, TICKET_CLOSE_PATTERN)


def queue_data(status: str, page: int) -> str:
    """status: o — ждут ответа сотрудника, a — отвечено."""
    return f"sq:{status}:{page}"


def parse_queue(data: str | None) -> tuple[str, int] | None:
    """-> (статус обращения: open | answered, страница)."""
    if not data or not re.match(QUEUE_PATTERN, data):
        return None
    _, status, page = data.split(":")
    return ("open" if status == "o" else "answered"), int(page)


def staff_open_data(ticket_id: int) -> str:
    return f"sv:{ticket_id}"


def staff_reply_data(ticket_id: int) -> str:
    return f"sr:{ticket_id}"


def staff_close_data(ticket_id: int) -> str:
    return f"sx:{ticket_id}"


def parse_staff_open(data: str | None) -> int | None:
    return _id_after_prefix(data, STAFF_OPEN_PATTERN)


def parse_staff_reply(data: str | None) -> int | None:
    return _id_after_prefix(data, STAFF_REPLY_PATTERN)


def parse_staff_close(data: str | None) -> int | None:
    return _id_after_prefix(data, STAFF_CLOSE_PATTERN)
