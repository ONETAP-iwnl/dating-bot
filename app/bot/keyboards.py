from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

import re

from app.bot import callbacks, texts
from app.core.roles import Role, has_role

Button = tuple[str, str]  # (текст, callback_data)


def kb(*rows: list[Button]) -> InlineKeyboardMarkup:
    """Inline-клавиатура из рядов кнопок (текст, callback_data)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
            for row in rows
            if row
        ]
    )


def main_menu(role: str) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=texts.BTN_VIEW)],
        [KeyboardButton(text=texts.BTN_INCOMING), KeyboardButton(text=texts.BTN_MATCHES)],
        [KeyboardButton(text=texts.BTN_PROFILE)],
    ]
    staff = []
    if has_role(role, Role.MODERATOR):
        staff.append(KeyboardButton(text=texts.BTN_MOD))
    if has_role(role, Role.ADMIN):
        staff.append(KeyboardButton(text=texts.BTN_ADMIN))
    if staff:
        rows.append(staff)
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


# --- регистрация ---------------------------------------------------------------------------

BACK: Button = (texts.BTN_BACK, "reg:back")


def reg_gender_kb() -> InlineKeyboardMarkup:
    return kb([(texts.GENDER_LABELS["male"], "reg:gender:male"), (texts.GENDER_LABELS["female"], "reg:gender:female")])


def reg_looking_kb() -> InlineKeyboardMarkup:
    return kb(
        [(label, f"reg:look:{key}") for key, label in texts.LOOKING_LABELS.items()],
        [BACK],
    )


def reg_back_kb() -> InlineKeyboardMarkup:
    return kb([BACK])


def reg_description_kb() -> InlineKeyboardMarkup:
    return kb([(texts.BTN_SKIP, "reg:skip")], [BACK])


def reg_photos_kb(has_photos: bool) -> InlineKeyboardMarkup:
    return kb([(texts.BTN_DONE, "reg:photos_done")] if has_photos else [], [BACK])


def reg_confirm_kb(retry_username: bool = False) -> InlineKeyboardMarkup:
    if retry_username:
        return kb([(texts.BTN_CHECK, "reg:confirm")])
    return kb([(texts.BTN_CONFIRM, "reg:confirm"), (texts.BTN_REDO, "reg:redo")])


# --- моя анкета ----------------------------------------------------------------------------


def profile_kb(photo_count: int, index: int, paused: bool) -> InlineKeyboardMarkup:
    edit = texts.PROFILE_BTN_EDIT
    rows: list[list[Button]] = []
    if photo_count > 1:
        rows.append(
            [
                ("◀", f"pv:{(index - 1) % photo_count}"),
                (f"{index + 1}/{photo_count}", "noop"),
                ("▶", f"pv:{(index + 1) % photo_count}"),
            ]
        )
    rows += [
        [(edit["nickname"], "me:edit:nickname"), (edit["age"], "me:edit:age")],
        [(edit["group"], "me:edit:group"), (edit["description"], "me:edit:description")],
        [(edit["photos"], "me:edit:photos")],
        [(edit["gender"], "me:edit:gender"), (edit["looking"], "me:edit:looking")],
        [(texts.BTN_RESUME if paused else texts.BTN_PAUSE, "me:pause")],
        [(texts.BTN_DELETE, "me:delete")],
    ]
    return kb(*rows)


def cancel_kb(extra: list[Button] | None = None) -> InlineKeyboardMarkup:
    return kb(extra or [], [(texts.BTN_CANCEL, "me:cancel")])


def gender_edit_kb() -> InlineKeyboardMarkup:
    return kb(
        [(texts.GENDER_LABELS["male"], "me:gender:male"), (texts.GENDER_LABELS["female"], "me:gender:female")],
        [(texts.BTN_CANCEL, "me:cancel")],
    )


def looking_edit_kb() -> InlineKeyboardMarkup:
    return kb(
        [(label, f"me:look:{key}") for key, label in texts.LOOKING_LABELS.items()],
        [(texts.BTN_CANCEL, "me:cancel")],
    )


def delete_confirm_kb() -> InlineKeyboardMarkup:
    return kb([(texts.BTN_DELETE_YES, "me:delete:yes"), (texts.BTN_CANCEL, "me:cancel")])


def photo_manager_kb(count: int) -> InlineKeyboardMarkup:
    rows: list[list[Button]] = []
    if count > 1:
        rows.append([(f"🗑 {i + 1}", f"ph:del:{i}") for i in range(count)])
        rows.append([(f"⭐ {i + 1}", f"ph:main:{i}") for i in range(1, count)])
    rows.append([(texts.BTN_REPLACE_ALL, "ph:replace")])
    rows.append([(texts.BTN_DONE, "ph:done")])
    return kb(*rows)


# --- карточки чужих анкет ------------------------------------------------------------------------

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")


def safe_username(username: str | None) -> str | None:
    """Юзернейм, из которого можно безопасно собрать ссылку t.me, иначе None."""
    return username if username and _USERNAME_RE.match(username) else None


def card_kb(
    target_id: int, mode: str, photo_count: int, index: int, link_username: str | None = None
) -> InlineKeyboardMarkup | None:
    """Кнопки карточки: ссылка на юзернейм, листание фото, оценки 1–10, «Пропустить».

    Режим m (матч) показывает ссылку на юзернейм и листание фото, без оценок."""
    rows: list[list[InlineKeyboardButton]] = []
    if link_username:
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.BTN_WRITE.format(username=link_username),
                    url=f"https://t.me/{link_username}",
                )
            ]
        )
    if photo_count > 1:
        rows.append(
            [
                InlineKeyboardButton(
                    text="◀", callback_data=callbacks.nav_data(target_id, (index - 1) % photo_count, mode)
                ),
                InlineKeyboardButton(text=f"{index + 1}/{photo_count}", callback_data="noop"),
                InlineKeyboardButton(
                    text="▶", callback_data=callbacks.nav_data(target_id, (index + 1) % photo_count, mode)
                ),
            ]
        )
    if mode != "m":
        for scores in (range(1, 6), range(6, 11)):
            rows.append(
                [
                    InlineKeyboardButton(
                        text=str(score), callback_data=callbacks.rate_data(target_id, score, mode)
                    )
                    for score in scores
                ]
            )
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.BTN_SKIP_CARD, callback_data=callbacks.skip_data(target_id, mode)
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def digest_kb() -> InlineKeyboardMarkup:
    return kb([(texts.BTN_SHOW_INCOMING, callbacks.INCOMING_OPEN)])


def open_kb(target_id: int, mode: str) -> InlineKeyboardMarkup:
    """Кнопка в уведомлении: открыть анкету того, кто оценил (n) или матч (m)."""
    label = texts.BTN_SEE_WHO if mode == "n" else texts.BTN_SEE_MATCH
    return kb([(label, callbacks.open_data(target_id, mode))])


def matches_kb(matches: list[tuple[int, str, int]]) -> InlineKeyboardMarkup:
    """Список «Взаимные»: по кнопке на человека, (id, ник, возраст)."""
    return kb(*[[(f"{nickname}, {age}", callbacks.match_data(user_id))] for user_id, nickname, age in matches])
