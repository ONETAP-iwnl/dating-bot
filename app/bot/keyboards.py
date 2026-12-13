from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

import re

from app.bot import callbacks, texts
from app.core.complaint_rules import REASON_CODES, REASON_TITLES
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
    target_id: int,
    mode: str,
    photo_count: int,
    index: int,
    link_username: str | None = None,
    attached: bool = False,
    pager: tuple[int, int] | None = None,
) -> InlineKeyboardMarkup | None:
    """Кнопки карточки: ссылка на юзернейм, листание фото, оценки 1–10, «Написать», «Жалоба».

    attached — к оценке уже прикреплено сообщение; pager — (номер, всего) в списке входящих.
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
                    text=texts.BTN_ATTACH_DONE if attached else texts.BTN_ATTACH,
                    callback_data=callbacks.write_data(target_id, mode),
                )
            ]
        )
    if pager is not None and pager[1] > 1:
        position, total = pager
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.BTN_PREV, callback_data=callbacks.pager_data(target_id, "p")
                ),
                InlineKeyboardButton(text=f"{position}/{total}", callback_data="noop"),
                InlineKeyboardButton(
                    text=texts.BTN_NEXT, callback_data=callbacks.pager_data(target_id, "n")
                ),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=texts.BTN_COMPLAINT, callback_data=callbacks.complaint_data(target_id, mode)
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def write_cancel_kb() -> InlineKeyboardMarkup:
    return kb([(texts.WRITE_CANCEL, callbacks.WRITE_CANCEL)])


def staff_notice_kb(message_id: int) -> InlineKeyboardMarkup:
    return kb([(texts.BTN_STAFF_READ, callbacks.staff_read_data(message_id))])


def digest_kb() -> InlineKeyboardMarkup:
    return kb([(texts.BTN_SHOW_INCOMING, callbacks.INCOMING_OPEN)])


def open_kb(target_id: int, mode: str) -> InlineKeyboardMarkup:
    """Кнопка в уведомлении: открыть анкету того, кто оценил (n) или матч (m)."""
    label = texts.BTN_SEE_WHO if mode == "n" else texts.BTN_SEE_MATCH
    return kb([(label, callbacks.open_data(target_id, mode))])


def matches_kb(matches: list[tuple[int, str, int]]) -> InlineKeyboardMarkup:
    """Список «Взаимные»: по кнопке на человека, (id, ник, возраст)."""
    return kb(*[[(f"{nickname}, {age}", callbacks.match_data(user_id))] for user_id, nickname, age in matches])


def reasons_kb(target_id: int, mode: str) -> InlineKeyboardMarkup:
    rows = [
        [(REASON_TITLES[reason], callbacks.reason_data(target_id, code, mode))]
        for code, reason in REASON_CODES.items()
    ]
    rows.append([(texts.BTN_CANCEL_SHORT, callbacks.CANCEL_COMPLAINT)])
    return kb(*rows)


def comment_kb() -> InlineKeyboardMarkup:
    return kb([(texts.BTN_NO_COMMENT, "cc:skip"), (texts.BTN_CANCEL_SHORT, callbacks.CANCEL_COMPLAINT)])


# --- модерация -----------------------------------------------------------------------------------


def mod_menu_kb(complaints: int, reviews: int, banned: int) -> InlineKeyboardMarkup:
    return kb(
        [(texts.MOD_BTN_COMPLAINTS.format(count=complaints), "md:c")],
        [(texts.MOD_BTN_REVIEWS.format(count=reviews), "md:r")],
        [(texts.MOD_BTN_BANNED.format(count=banned), "md:b:0")],
        [(texts.MOD_BTN_SEARCH, "md:s")],
    )


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return kb([(texts.MOD_BTN_BACK, "md:menu")])


def complaint_decision_kb(target_id: int) -> InlineKeyboardMarkup:
    return kb(
        [
            (texts.MOD_BTN_BAN, f"mc:ban:{target_id}"),
            (texts.MOD_BTN_DISMISS, f"mc:ok:{target_id}"),
        ],
        [(texts.MOD_BTN_COMMENT, f"mc:cm:{target_id}")],
        [(texts.MOD_BTN_WRITE, f"mw:{target_id}")],
        [(texts.MOD_BTN_BACK, "md:menu")],
    )


def review_kb(target_id: int) -> InlineKeyboardMarkup:
    return kb(
        [
            (texts.MOD_BTN_APPROVE, f"mr:ok:{target_id}"),
            (texts.MOD_BTN_BAN, f"mr:ban:{target_id}"),
        ],
        [(texts.MOD_BTN_WRITE, f"mw:{target_id}")],
        [(texts.MOD_BTN_NEXT, f"mr:nx:{target_id}")],
        [(texts.MOD_BTN_BACK, "md:menu")],
    )


def banned_list_kb(
    rows: list[tuple[int, str, int, str | None]], page: int, total_pages: int
) -> InlineKeyboardMarkup:
    buttons: list[list[Button]] = []
    for user_id, nickname, age, username in rows:
        title = f"{nickname}, {age}" if nickname else "анкета удалена"
        if username:
            title += f" · @{username}"
        buttons.append([(title[:60], f"mb:open:{user_id}")])
    nav: list[Button] = []
    if page > 0:
        nav.append((texts.MOD_BTN_PREV_PAGE, f"md:b:{page - 1}"))
    if page + 1 < total_pages:
        nav.append((texts.MOD_BTN_NEXT_PAGE, f"md:b:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([(texts.MOD_BTN_BACK, "md:menu")])
    return kb(*buttons)


def person_kb(target_id: int, status: str, needs_review: bool) -> InlineKeyboardMarkup:
    """Кнопки под найденной или открытой из списка анкетой."""
    rows: list[list[Button]] = []
    if status in ("shadow_banned", "auto_hidden"):
        rows.append([(texts.MOD_BTN_UNBAN, f"mb:un:{target_id}")])
    else:
        rows.append([(texts.MOD_BTN_BAN, f"mb:ban:{target_id}")])
        if needs_review:
            rows.append([(texts.MOD_BTN_APPROVE, f"mb:ap:{target_id}")])
    rows.append([(texts.MOD_BTN_WRITE, f"mw:{target_id}")])
    rows.append([(texts.MOD_BTN_BACK, "md:menu")])
    return kb(*rows)


# --- админ-панель --------------------------------------------------------------------------------


def admin_menu_kb() -> InlineKeyboardMarkup:
    return kb(
        [(texts.ADMIN_BTN_STATS, "ad:st:d"), ("📋 Логи", "ad:logs")],
        [(texts.ADMIN_BTN_MODS, "ad:mods")],
        [(texts.ADMIN_BTN_SETTINGS, "ad:set")],
        [(texts.ADMIN_BTN_SEARCH, "md:s")],
    )


def logs_kb(page: int, total_pages: int) -> InlineKeyboardMarkup:
    nav: list[Button] = []
    if page > 0:
        nav.append(("◀ Назад", f"ad:logs:{page - 1}"))
    if page + 1 < total_pages:
        nav.append(("Вперёд ▶", f"ad:logs:{page + 1}"))
    return kb([("🔄 Обновить", f"ad:logs:{page}")], nav, [(texts.ADMIN_BTN_BACK, "ad:menu")])


def stats_kb(period: str) -> InlineKeyboardMarkup:
    titles = (("d", "Сутки"), ("w", "7 дней"), ("m", "30 дней"), ("a", "Всё время"))
    row = [((f"• {title}" if code == period else title), f"ad:st:{code}") for code, title in titles]
    return kb(row, [(texts.ADMIN_BTN_REFRESH, f"ad:sr:{period}")], [(texts.ADMIN_BTN_BACK, "ad:menu")])


def moderators_kb(moderators: list[tuple[int, str | None, int]]) -> InlineKeyboardMarkup:
    rows: list[list[Button]] = []
    for user_id, username, decisions in moderators:
        name = f"@{username}" if username else str(user_id)
        rows.append([(f"{name} · решений: {decisions}"[:60], f"ad:mr:{user_id}")])
    rows.append([(texts.ADMIN_BTN_ADD_MOD, "ad:ma")])
    rows.append([(texts.ADMIN_BTN_BACK, "ad:menu")])
    return kb(*rows)


def settings_kb(count: int) -> InlineKeyboardMarkup:
    numbers = [(str(i + 1), f"ad:sk:{i}") for i in range(count)]
    rows = [numbers[i : i + 5] for i in range(0, len(numbers), 5)]
    rows.append([(texts.ADMIN_BTN_BACK, "ad:menu")])
    return kb(*rows)


def setting_bool_kb(index: int) -> InlineKeyboardMarkup:
    return kb(
        [("Включить", f"ad:sb:{index}:1"), ("Выключить", f"ad:sb:{index}:0")],
        [(texts.ADMIN_BTN_BACK, "ad:set")],
    )


def setting_int_kb() -> InlineKeyboardMarkup:
    return kb([(texts.ADMIN_BTN_BACK, "ad:set")])
