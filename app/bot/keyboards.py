from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from app.bot import texts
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
