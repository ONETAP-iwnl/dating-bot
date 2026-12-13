
"""Просмотр журнала автомодерации анкет."""
import math
from datetime import timezone
from html import escape

from aiogram import F, Router, Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message, InputMediaPhoto
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.services import moderation as moderation_service
from app.services.profile_logs import latest_logs, get_log, clear_logs

router = Router(name="admin_logs")

RESULT_TITLES = {
    "auto_approved": "🟢 Прошла автопроверку",
    "manual_review": "🟡 Отправлена на ручную модерацию",
    "approved": "🟢 Одобрена модератором",
    "rejected": "🔴 Отклонена модератором",
}


def format_logs(rows, page: int, pages: int, total: int) -> str:
    lines = [
        f"📋 <b>Анкеты автомодерации</b> · страница {page + 1}/{pages}",
        f"Всего анкет: {total}",
        "",
    ]

    if not rows:
        lines.append("Записей пока нет.")
        return "\n".join(lines)

    for index, (item, username) in enumerate(rows, start=1):
        snapshot = item.snapshot or {}
        nickname = escape(snapshot.get("nickname") or "Без имени")
        age = snapshot.get("age", "—")
        who = f"@{escape(username)}" if username else f"ID {item.user_id}"
        result = RESULT_TITLES.get(item.result, "⚪ " + escape(item.result))
        dt = item.created_at.astimezone(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")

        lines.extend([
            f"<b>{index}. {nickname}, {age}</b>",
            f"{who} · {result}",
            f"<code>{dt}</code>",
            "",
        ])

    lines.append("Открой анкету кнопкой ниже.")
    return "\n".join(lines)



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
    rows, total = await latest_logs(session, 5, page * 5)
    pages = max(1, math.ceil(total / 5))

    if page >= pages:
        page = pages - 1
        rows, total = await latest_logs(session, 5, page * 5)

    body = format_logs(rows, page, pages, total)
    log_ids = [item.id for item, _ in rows if item.snapshot]

    try:
        await callback.message.edit_text(
            body,
            reply_markup=keyboards.logs_kb(page, pages, log_ids),
        )
        await callback.answer("Обновлено")
    except TelegramBadRequest as error:
        if "message is not modified" in str(error).lower():
            await callback.answer("Уже актуально")
        else:
            await callback.answer("Не удалось обновить", show_alert=True)



@router.callback_query(F.data.regexp(r"^ad:logopen:\d+$"))
async def on_log_open(callback: CallbackQuery, bot: Bot, session: AsyncSession) -> None:
    log_id = int((callback.data or "").rsplit(":", 1)[1])
    item = await get_log(session, log_id)

    if item is None or not item.snapshot:
        await callback.answer("Запись уже удалена или недоступна.", show_alert=True)
        return

    snapshot = item.snapshot
    photo_ids = [
        photo["file_id"]
        for photo in snapshot.get("photos", [])[:3]
        if photo.get("file_id")
    ]

    if len(photo_ids) > 1:
        media = [InputMediaPhoto(media=file_id) for file_id in photo_ids]
        await bot.send_media_group(callback.from_user.id, media)
    elif photo_ids:
        await bot.send_photo(callback.from_user.id, photo_ids[0])

    username = f"@{escape(snapshot['username'])}" if snapshot.get("username") else "нет username"
    gender = {"male": "Мужчина", "female": "Женщина"}.get(
        snapshot.get("gender"), snapshot.get("gender") or "—"
    )
    looking = {"male": "Мужчин", "female": "Женщин", "any": "Всех"}.get(
        snapshot.get("looking_for"), snapshot.get("looking_for") or "—"
    )

    caption = "\n".join([
        f"<b>{escape(snapshot.get('nickname') or 'Без имени')}, {snapshot.get('age', '—')}</b>",
        f"Группа: {escape(snapshot.get('group_name') or '—')}",
        f"Пол: {escape(gender)} · Кого ищет: {escape(looking)}",
        f"Описание: {escape(snapshot.get('description') or 'не заполнено')}",
        f"Пользователь: {username} · ID <code>{snapshot['user_id']}</code>",
        f"Статус анкеты: {escape(snapshot.get('status') or 'неизвестен')}",
        f"Результат: {RESULT_TITLES.get(item.result, escape(item.result))}",
    ])

    if item.details and item.result == "manual_review":
        caption += f"\nПричина: {escape(item.details[:250])}"

    await bot.send_message(
        callback.from_user.id,
        caption,
        reply_markup=keyboards.log_profile_kb(item.id, int(snapshot["user_id"])),
    )
    await callback.answer()


@router.callback_query(F.data.regexp(r"^ad:logban:\d+:\d+$"))
async def on_log_shadow_ban(callback: CallbackQuery, session: AsyncSession) -> None:
    _, _, log_id, target_id = (callback.data or "").split(":")
    item = await get_log(session, int(log_id))

    if item is None or not item.snapshot or int(item.snapshot.get("user_id", 0)) != int(target_id):
        await callback.answer("Запись лога не найдена.", show_alert=True)
        return

    try:
        changed = await moderation_service.ban(
            session,
            callback.from_user.id,
            int(target_id),
            "Теневой бан из логов автомодерации",
        )
    except moderation_service.ModerationError as error:
        await callback.answer(str(error), show_alert=True)
        return

    await callback.answer(
        "Пользователь отправлен в теневой бан." if changed else "Уже в теневом бане.",
        show_alert=True,
    )

    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(
                reply_markup=keyboards.log_profile_kb(int(log_id), int(target_id), banned=True)
            )
        except TelegramBadRequest:
            pass


@router.callback_query(F.data.regexp(r"^ad:logclear:\d+$"))
async def on_log_clear(callback: CallbackQuery, session: AsyncSession) -> None:
    page = int((callback.data or "").rsplit(":", 1)[1])
    rows, _ = await latest_logs(session, 5, page * 5)
    deleted = await clear_logs(session, [item.id for item, _ in rows])

    await callback.answer(f"Очищено записей: {deleted}", show_alert=True)

    if isinstance(callback.message, Message):
        await on_logs_refresh(callback.message, session, page)


async def on_logs_refresh(message: Message, session: AsyncSession, page: int) -> None:
    rows, total = await latest_logs(session, 5, page * 5)
    pages = max(1, math.ceil(total / 5))
    if page >= pages:
        page = pages - 1
        rows, total = await latest_logs(session, 5, page * 5)

    await message.edit_text(
        format_logs(rows, page, pages, total),
        reply_markup=keyboards.logs_kb(
            page, pages, [item.id for item, _ in rows if item.snapshot]
        ),
    )
