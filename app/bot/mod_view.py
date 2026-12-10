"""Показ анкеты и сводок модератору. Только для сотрудников."""

from datetime import datetime

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import cards, texts
from app.bot.captions import card_caption, esc
from app.models import User
from app.core.complaint_rules import REASON_TITLES
from app.services import photos as photos_service
from app.services import profiles as profiles_service
from app.services.moderation import ComplaintSummary
from app.storage.base import PhotoStorage


def _day(moment: datetime) -> str:
    return moment.strftime("%d.%m.%Y")


async def send_profile(
    bot: Bot, session: AsyncSession, storage: PhotoStorage, chat_id: int, target_id: int
) -> bool:
    """Шлёт анкету целиком: все фото (альбомом), подпись, юзернейм, ID и статус."""
    profile = await profiles_service.get_profile(session, target_id)
    user = await session.get(User, target_id)
    if profile is None or user is None:
        return False
    username = f"@{esc(user.username)}" if user.username else "нет юзернейма"
    status = texts.STATUS_TITLES.get(profile.status, profile.status)
    review = " · ждёт проверки" if profile.needs_review else ""
    footer = f"{username} · ID <code>{target_id}</code>\nСтатус: {status}{review}"
    caption = card_caption(
        profile.nickname or "(анкета удалена)",
        profile.age,
        profile.group_name or "—",
        profile.description,
        footer,
    )
    photos = await photos_service.list_photos(session, target_id)
    if len(photos) >= 2:
        await cards.send_album(bot, chat_id, photos, session, storage, caption)
    elif len(photos) == 1:
        await cards.send_photo_card(bot, chat_id, photos[0], session, storage, caption)
    else:
        await bot.send_message(chat_id, caption)
    return True


def complaint_text(summary: ComplaintSummary) -> str:
    lines = ["<b>⚠️ Жалобы на анкету</b>"]
    for reason, count in summary.reasons:
        lines.append(f"• {REASON_TITLES.get(reason, reason)}: {count}")
    if summary.comments:
        lines.append("")
        lines.append("<b>Комментарии жалобщиков</b>")
        for reason, comment in summary.comments:
            title = REASON_TITLES.get(reason, reason)
            lines.append(f"• {title}: {esc(comment)}")
    lines.append("")
    lines.append(f"Закрытых жалоб раньше: {summary.total_before}")
    if summary.history:
        lines.append("<b>История решений</b>")
        for moment, action, comment in summary.history:
            title = texts.ACTION_TITLES.get(action, action)
            tail = f" — {esc(comment)}" if comment else ""
            lines.append(f"• {_day(moment)}: {title}{tail}")
    return "\n".join(lines)


def person_text(
    role: str, history: list[tuple[datetime, str, str | None]], flagged: bool
) -> str:
    """Под найденной анкетой: роль, история модерации и флажок «серийный жалобщик»."""
    lines = [f"Роль: {texts.ROLE_TITLES.get(role, role)}"]
    if flagged:
        lines.append(texts.FLAGGED_REPORTER)
    if history:
        lines.append("<b>История модерации</b>")
        for moment, action, comment in history:
            title = texts.ACTION_TITLES.get(action, action)
            tail = f" — {esc(comment)}" if comment else ""
            lines.append(f"• {_day(moment)}: {title}{tail}")
    else:
        lines.append("Истории модерации нет.")
    lines.append("")
    lines.append("Что сделать с анкетой?")
    return "\n".join(lines)
