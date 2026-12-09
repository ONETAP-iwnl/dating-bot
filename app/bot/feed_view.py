"""Карточка чужой анкеты: фото, подпись и кнопки. Общая для бота и воркера (уведомления)."""

from dataclasses import dataclass
from typing import Any

from aiogram.types import InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.bot.captions import card_caption
from app.models import Photo, User
from app.services import feed as feed_service
from app.services import photos as photos_service
from app.services import profiles as profiles_service


@dataclass
class CardView:
    photo: Photo
    caption: str
    markup: InlineKeyboardMarkup | None


async def build_card(
    session: AsyncSession,
    viewer_id: int,
    target_id: int,
    mode: str,
    index: int,
    settings: dict[str, Any],
) -> CardView | None:
    """Собирает карточку анкеты target для зрителя viewer. None — показывать нельзя.

    mode: f — лента, i — список входящих, n — уведомление, m — матч (см. callbacks.py)."""
    profile = await profiles_service.get_profile(session, target_id)
    if not profiles_service.is_ready(profile):
        return None
    # Забаненных и скрытых модерацией не показываем никому. В матче допустима пауза:
    # человек сам скрылся из ленты, но писать ему всё ещё можно
    allowed = ("active", "paused") if mode == "m" else ("active",)
    if profile.status not in allowed:
        return None

    photos = await photos_service.list_photos(session, target_id)
    if not photos:
        return None
    index %= len(photos)

    user = await session.get(User, target_id)
    username = keyboards.safe_username(user.username if user else None)

    footer: str | None = None
    link: str | None = None
    if mode in ("i", "n"):
        score = await feed_service.incoming_score(session, viewer_id, target_id)
        if score is not None:
            footer = texts.SCORE_FOOTER.format(score=score)
        if settings["REVEAL_USERNAME_ON_INCOMING"]:
            link = username
    elif mode == "m":
        lines = [texts.MATCH_FOOTER]
        theirs = await feed_service.incoming_score(session, viewer_id, target_id)
        mine = await feed_service.incoming_score(session, target_id, viewer_id)
        if theirs is not None:
            lines.append(texts.SCORE_FOOTER.format(score=theirs))
        if mine is not None:
            lines.append(texts.MY_SCORE_FOOTER.format(score=mine))
        if not username:
            lines.append(texts.MATCH_NO_USERNAME)
        footer = "\n".join(lines)
        link = username

    caption = card_caption(profile.nickname, profile.age, profile.group_name, profile.description, footer)
    markup = keyboards.card_kb(target_id, mode, len(photos), index, link)
    return CardView(photos[index], caption, markup)
