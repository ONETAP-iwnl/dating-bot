"""Просмотр журнала новых и изменённых анкет."""
import math
from datetime import timezone
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.services.profile_logs import latest_logs

router = Router(name="admin_logs")

EVENT_TITLES = {
    "profile_created": "Новая анкета",
    "profile_updated": "Изменение анкеты",
    "photo_upload": "Загрузка фото",
    "profile_moderation": "Решение модератора",
}
RESULT_TITLES = {
    "auto_approved": "✅ Прошла автомодерацию",
    "manual_review": "🟡 Отправлена на ручную модерацию",
    "approved": "✅ Одобрена модератором",
    "rejected": "⛔ Отклонена модератором",
}


def format_logs(rows) -> str:
    if not rows:
        return "📋 <b>Логи анкет</b>\n\nПока событий нет."
    lines = ["📋 <b>Логи анкет</b>", ""]
    for item, username in rows:
        dt = item.created_at.astimezone(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
        event = EVENT_TITLES.get(item.event, item.event)
        result = RESULT_TITLES.get(item.result, item.result)
        who = f"@{username}" if username else f"ID {item.user_id}"
        line = f"<b>{escape(event)}</b> · {escape(who)}\n{escape(result)}\n<code>{dt}</code>"
        if item.details:
            line += f"\nПричина: {escape(item.details[:350])}"
        lines.append(line)
    return "\n\n".join(lines)


@router.callback_query(F.data.regexp(r"^ad:logs(?::\d+)?$"))
async def on_logs(callback: CallbackQuery, session: AsyncSession) -> None:
    if not isinstance(callback.message, Message):
        await callback.answer(texts.STALE_BUTTON)
        return
    try:
        page = int((callback.data or "").rsplit(":", 1)[1]) if ":" in (callback.data or "") else 0
    except ValueError:
        page = 0
    page = max(0, page)
    rows, total = await latest_logs(session, 15, page * 15)
    pages = max(1, math.ceil(total / 15))
    if page >= pages:
        page = pages - 1
        rows, total = await latest_logs(session, 15, page * 15)
    body = format_logs(rows)
    if total:
        body = body.replace("<b>Логи анкет</b>", f"<b>Логи анкет</b> · страница {page + 1}/{pages} · всего {total}")
    await callback.answer()
    try:
        await callback.message.edit_text(body, reply_markup=keyboards.logs_kb(page, pages))
    except TelegramBadRequest:
        pass
