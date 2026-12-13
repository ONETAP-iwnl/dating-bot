"""Моя анкета: листание фото, правка полей и фото, пауза, удаление (раздел 4.4 ТЗ).

Роутер целиком закрыт фильтром HasProfile: без готовой анкеты сюда не попасть.
Любая правка ника, возраста, группы, описания и фото отправляет анкету на проверку модератору.
"""

from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.bot.filters import HasProfile
from app.bot.photo_intake import intake_photo, replace_flag_key
from app.bot.routers.user.registration import clear_markup
from app.bot.states import EditStates
from app.bot.views import show_my_profile
from app.services import photos as photos_service
from app.services import profiles as profiles_service
from app.core.ad_filter import find_ads
from app.services.profile_logs import add_log
from app.services.validation import (
    ValidationError,
    validate_age,
    validate_description,
    validate_group,
    validate_nickname,
)
from app.storage.base import PhotoStorage

router = Router(name="user_profile")
router.message.filter(HasProfile())
router.callback_query.filter(HasProfile())

# Состояние → (колонка в БД, проверка)
TEXT_FIELDS = {
    "nickname": ("nickname", lambda raw, s: validate_nickname(raw)),
    "age": ("age", lambda raw, s: validate_age(raw, s["MIN_AGE"])),
    "group": ("group_name", lambda raw, s: validate_group(raw)),
    "description": ("description", lambda raw, s: validate_description(raw, s["DESCRIPTION_MAX"])),
}
EDIT_STATES = {
    "nickname": EditStates.nickname,
    "age": EditStates.age,
    "group": EditStates.group,
    "description": EditStates.description,
}


async def under_edit_limit(redis: Redis, user_id: int, limit: int) -> bool:
    key = f"edits:{user_id}:{datetime.now(UTC):%Y%m%d}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, 86400)
    return count <= limit


def _message(callback: CallbackQuery) -> Message | None:
    return callback.message if isinstance(callback.message, Message) else None


# --- команды и общая логика, которыми пользуются и кнопки, и /pause, /delete --------------------


async def ask_delete(bot: Bot, chat_id: int) -> None:
    await bot.send_message(chat_id, texts.DELETE_ASK, reply_markup=keyboards.delete_confirm_kb())


# --- листание фото ---------------------------------------------------------------------------


@router.callback_query(F.data.startswith("pv:"))
async def on_photo_page(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    message = _message(callback)
    try:
        index = int((callback.data or "").split(":")[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    await callback.answer()
    if message is not None:
        await show_my_profile(
            bot, callback.from_user.id, callback.from_user.id, session, redis, photo_storage, index, edit=message
        )


# --- правка текстовых полей --------------------------------------------------------------------


@router.callback_query(F.data.in_({f"me:edit:{name}" for name in EDIT_STATES}))
async def on_edit_text_field(
    callback: CallbackQuery, state: FSMContext, bot: Bot, app_settings: dict
) -> None:
    field = (callback.data or "").split(":")[2]
    await callback.answer()
    await state.set_state(EDIT_STATES[field])
    text = texts.EDIT_ASK[field].format(max=app_settings["DESCRIPTION_MAX"])
    extra = [(texts.BTN_DESC_CLEAR, "me:desc_clear")] if field == "description" else None
    await bot.send_message(callback.from_user.id, text, reply_markup=keyboards.cancel_kb(extra))


@router.message(StateFilter(EditStates.nickname, EditStates.age, EditStates.group, EditStates.description), F.text)
async def on_edit_text(
    message: Message,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    if message.from_user is None or message.text is None:
        return
    field = (await state.get_state() or "").split(":")[-1]
    if field not in TEXT_FIELDS:
        return
    column, validate = TEXT_FIELDS[field]
    try:
        value = validate(message.text, app_settings)
    except ValidationError as error:
        await message.answer(texts.EDIT_RETRY.format(error=error), reply_markup=keyboards.cancel_kb())
        return

    user_id = message.from_user.id
    if not await under_edit_limit(redis, user_id, app_settings["EDITS_DAILY_LIMIT"]):
        await state.clear()
        await message.answer(texts.EDIT_LIMIT)
        return
    await profiles_service.update_profile(session, user_id, **{column: value, "needs_review": True})
    details = f"Изменено поле: {field}"
    ad_reasons = find_ads(value) if app_settings["AD_FILTER_ENABLED"] and isinstance(value, str) else []
    if ad_reasons:
        details += f"; похоже на рекламу: {', '.join(ad_reasons)}"
    await add_log(session, user_id, "profile_updated", "manual_review", details)
    await state.clear()
    await message.answer(texts.SAVED)
    await show_my_profile(bot, user_id, user_id, session, redis, photo_storage)


@router.message(StateFilter(EditStates.nickname, EditStates.age, EditStates.group, EditStates.description))
async def on_edit_not_text(message: Message) -> None:
    await message.answer(texts.NEED_TEXT, reply_markup=keyboards.cancel_kb())


@router.callback_query(StateFilter(EditStates.description), F.data == "me:desc_clear")
async def on_clear_description(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    user_id = callback.from_user.id
    await callback.answer()
    await clear_markup(callback)
    await profiles_service.update_profile(session, user_id, description=None, needs_review=True)
    await add_log(session, user_id, "profile_updated", "manual_review", "Удалено описание")
    await state.clear()
    await bot.send_message(user_id, texts.SAVED)
    await show_my_profile(bot, user_id, user_id, session, redis, photo_storage)


# --- пол и «кого показывать» -------------------------------------------------------------------


@router.callback_query(F.data == "me:edit:gender")
async def on_edit_gender(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    await bot.send_message(callback.from_user.id, texts.ASK_NEW_GENDER, reply_markup=keyboards.gender_edit_kb())


@router.callback_query(F.data.startswith("me:gender:"))
async def on_set_gender(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    value = (callback.data or "").split(":")[2]
    if value not in texts.GENDER_LABELS:
        await callback.answer(texts.STALE_BUTTON)
        return
    user_id = callback.from_user.id
    try:
        await profiles_service.change_gender(session, user_id, value)
    except profiles_service.ProfileError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await add_log(session, user_id, "profile_updated", "manual_review", "Изменён пол")
    await callback.answer()
    await clear_markup(callback)
    await bot.send_message(user_id, texts.SAVED)
    await show_my_profile(bot, user_id, user_id, session, redis, photo_storage)


@router.callback_query(F.data == "me:edit:looking")
async def on_edit_looking(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    await bot.send_message(callback.from_user.id, texts.ASK_NEW_LOOKING, reply_markup=keyboards.looking_edit_kb())


@router.callback_query(F.data.startswith("me:look:"))
async def on_set_looking(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    value = (callback.data or "").split(":")[2]
    if value not in texts.LOOKING_LABELS:
        await callback.answer(texts.STALE_BUTTON)
        return
    user_id = callback.from_user.id
    await profiles_service.update_profile(session, user_id, looking_for=value, needs_review=True)
    await add_log(session, user_id, "profile_updated", "manual_review", "Изменено поле: кого показывать")
    await callback.answer()
    await clear_markup(callback)
    await bot.send_message(user_id, texts.SAVED)
    await show_my_profile(bot, user_id, user_id, session, redis, photo_storage)


# --- фото --------------------------------------------------------------------------------------


async def send_photo_manager(
    bot: Bot, user_id: int, session: AsyncSession, settings: dict, prefix: str | None = None
) -> None:
    count = len(await photos_service.list_photos(session, user_id))
    text = texts.PHOTOS_MANAGE.format(count=count, max=settings["MAX_PHOTOS"])
    if prefix:
        text = f"{prefix}\n\n{text}"
    await bot.send_message(user_id, text, reply_markup=keyboards.photo_manager_kb(count))


@router.callback_query(F.data == "me:edit:photos")
async def on_edit_photos(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    app_settings: dict,
) -> None:
    await callback.answer()
    await state.set_state(EditStates.photos)
    await redis.delete(replace_flag_key(callback.from_user.id))
    await send_photo_manager(bot, callback.from_user.id, session, app_settings)


@router.message(EditStates.photos, F.photo)
async def on_edit_photo(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
    app_settings: dict,
    openai_api_key: str = "",
    photo_moderation_enabled: bool = True,
) -> None:
    result = await intake_photo(
        message, bot, session, redis, photo_storage, app_settings["MAX_PHOTOS"],
        openai_api_key, photo_moderation_enabled, app_settings["PHOTO_SCAN_ENABLED"],
    )
    if message.from_user is None:
        return
    await send_photo_manager(bot, message.from_user.id, session, app_settings, result.text)


@router.message(EditStates.photos)
async def on_edit_photo_not_photo(message: Message) -> None:
    await message.answer(texts.PHOTO_NOT_A_PHOTO)


@router.callback_query(EditStates.photos, F.data.regexp(r"^ph:(del|main):\d+$"))
async def on_photo_action(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    app_settings: dict,
) -> None:
    parts = (callback.data or "").split(":")
    try:
        index = int(parts[2])
    except (IndexError, ValueError):
        await callback.answer(texts.STALE_BUTTON)
        return
    user_id = callback.from_user.id
    try:
        if parts[1] == "del":
            await photos_service.delete_photo(session, user_id, index)
        else:
            await photos_service.make_main(session, user_id, index)
    except photos_service.PhotoError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await profiles_service.mark_for_review(session, user_id)
    await callback.answer()
    await clear_markup(callback)
    await send_photo_manager(bot, user_id, session, app_settings)


@router.callback_query(EditStates.photos, F.data == "ph:replace")
async def on_photo_replace(callback: CallbackQuery, bot: Bot, redis: Redis) -> None:
    # Старые фото сотрутся только когда придёт первое новое: если передумать, ничего не потеряется
    await redis.set(replace_flag_key(callback.from_user.id), 1, ex=3600)
    await callback.answer()
    await bot.send_message(callback.from_user.id, texts.PHOTOS_REPLACE_HINT)


@router.callback_query(EditStates.photos, F.data == "ph:done")
async def on_photos_done(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    user_id = callback.from_user.id
    if not await photos_service.list_photos(session, user_id):
        await callback.answer(texts.PHOTOS_NEED_ONE, show_alert=True)
        return
    await callback.answer()
    await clear_markup(callback)
    await redis.delete(replace_flag_key(user_id))
    await state.clear()
    await bot.send_message(user_id, texts.SAVED)
    await show_my_profile(bot, user_id, user_id, session, redis, photo_storage)


# --- пауза, удаление, отмена -------------------------------------------------------------------


@router.callback_query(F.data == "me:pause")
async def on_pause(
    callback: CallbackQuery,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    user_id = callback.from_user.id
    try:
        paused = await profiles_service.toggle_pause(session, redis, user_id)
    except profiles_service.ProfileError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await callback.answer(texts.PAUSED_ON if paused else texts.PAUSED_OFF)
    message = _message(callback)
    if message is not None and message.photo:
        # Обновляем ту же карточку: поменяются статус и кнопка
        await show_my_profile(bot, user_id, user_id, session, redis, photo_storage, edit=message)
    else:
        await show_my_profile(bot, user_id, user_id, session, redis, photo_storage)


@router.callback_query(F.data == "me:delete")
async def on_delete(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    await ask_delete(bot, callback.from_user.id)


@router.callback_query(F.data == "me:delete:yes")
async def on_delete_yes(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    user_id = callback.from_user.id
    await callback.answer()
    await clear_markup(callback)
    await state.clear()
    await profiles_service.delete_profile(session, redis, photo_storage, user_id)
    await bot.send_message(user_id, texts.DELETE_DONE, reply_markup=ReplyKeyboardRemove())


@router.callback_query(F.data == "me:cancel")
async def on_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    redis: Redis,
    photo_storage: PhotoStorage,
) -> None:
    user_id = callback.from_user.id
    await callback.answer()
    await clear_markup(callback)
    await state.clear()
    await redis.delete(replace_flag_key(user_id))
    await show_my_profile(bot, user_id, user_id, session, redis, photo_storage)
