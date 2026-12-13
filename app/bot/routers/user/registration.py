"""Регистрация анкеты по шагам (раздел 4.1 ТЗ).

Шаги: пол → кого показывать → ник → возраст → группа → описание → фото → подтверждение.
Ответы до подтверждения лежат в FSM (Redis), фото сохраняются сразу в БД и на диск.
На каждом шаге есть «Назад».
"""

from dataclasses import dataclass

from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.bot.photo_intake import intake_photo, replace_flag_key
from app.bot.states import RegStates
from app.bot.views import show_draft_preview
from app.core.ad_filter import find_ads
from app.services import photos as photos_service
from app.services import profiles as profiles_service
from app.services.profile_logs import add_log
from app.services.validation import (
    ValidationError,
    validate_age,
    validate_description,
    validate_group,
    validate_nickname,
)
from app.storage.base import PhotoStorage

router = Router(name="user_registration")

STEPS = ["gender", "looking_for", "nickname", "age", "group", "description", "photos", "confirm"]
STATE_OF = {
    "gender": RegStates.gender,
    "looking_for": RegStates.looking_for,
    "nickname": RegStates.nickname,
    "age": RegStates.age,
    "group": RegStates.group,
    "description": RegStates.description,
    "photos": RegStates.photos,
    "confirm": RegStates.confirm,
}
# Шаги с вводом текста: поле в FSM, проверка, следующий шаг
TEXT_STEPS = {
    "nickname": ("nickname", lambda raw, s: validate_nickname(raw), "age"),
    "age": ("age", lambda raw, s: validate_age(raw, s["MIN_AGE"]), "group"),
    "group": ("group", lambda raw, s: validate_group(raw), "description"),
    "description": (
        "description",
        lambda raw, s: validate_description(raw, s["DESCRIPTION_MAX"]),
        "photos",
    ),
}
REQUIRED = ("gender", "looking_for", "nickname", "age", "group")


@dataclass
class Ctx:
    """Всё, что нужно шагам регистрации. Чат с пользователем личный: chat_id == user_id."""

    bot: Bot
    user_id: int
    state: FSMContext
    session: AsyncSession
    storage: PhotoStorage
    settings: dict


async def clear_markup(callback: CallbackQuery) -> None:
    """Убирает кнопки у сообщения, на котором нажали, чтобы не нажимали дважды."""
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass


async def begin_registration(
    bot: Bot,
    user_id: int,
    state: FSMContext,
    session: AsyncSession,
    redis: Redis,
    storage: PhotoStorage,
    settings: dict,
) -> None:
    await state.clear()
    # Недозаполненная прошлая попытка: стираем её фото, чтобы не копились
    await photos_service.wipe_user_photos(session, storage, user_id)
    await redis.delete(replace_flag_key(user_id))
    await state.set_state(RegStates.age_confirm)
    button = texts.BTN_AGE_OK.format(age=settings["MIN_AGE"])
    await bot.send_message(user_id, texts.RULES, reply_markup=keyboards.kb([(button, "reg:age_ok")]))


async def ask_step(step: str, ctx: Ctx) -> None:
    await ctx.state.set_state(STATE_OF[step])
    send = ctx.bot.send_message
    uid, s = ctx.user_id, ctx.settings
    if step == "gender":
        await send(uid, texts.ASK_GENDER, reply_markup=keyboards.reg_gender_kb())
    elif step == "looking_for":
        await send(uid, texts.ASK_LOOKING_FOR, reply_markup=keyboards.reg_looking_kb())
    elif step == "nickname":
        await send(uid, texts.ASK_NICKNAME, reply_markup=keyboards.reg_back_kb())
    elif step == "age":
        await send(uid, texts.ASK_AGE, reply_markup=keyboards.reg_back_kb())
    elif step == "group":
        await send(uid, texts.ASK_GROUP, reply_markup=keyboards.reg_back_kb())
    elif step == "description":
        text = texts.ASK_DESCRIPTION.format(max=s["DESCRIPTION_MAX"])
        await send(uid, text, reply_markup=keyboards.reg_description_kb())
    elif step == "photos":
        count = len(await photos_service.list_photos(ctx.session, uid))
        text = texts.ASK_PHOTOS.format(count=count, max=s["MAX_PHOTOS"])
        await send(uid, text, reply_markup=keyboards.reg_photos_kb(count > 0))
    elif step == "confirm":
        data = await ctx.state.get_data()
        await show_draft_preview(ctx.bot, uid, uid, ctx.session, ctx.storage, data)
        await send(uid, texts.CONFIRM_ASK, reply_markup=keyboards.reg_confirm_kb())


def _current_step(state_name: str | None) -> str | None:
    # Имя состояния выглядит как "RegStates:nickname"
    return state_name.split(":")[1] if state_name and ":" in state_name else None


@router.callback_query(RegStates.age_confirm, F.data == "reg:age_ok")
async def on_age_ok(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    await callback.answer()
    await clear_markup(callback)
    await ask_step("gender", Ctx(bot, callback.from_user.id, state, session, photo_storage, app_settings))


@router.callback_query(RegStates.gender, F.data.startswith("reg:gender:"))
async def on_gender(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    value = (callback.data or "").split(":")[2]
    if value not in texts.GENDER_LABELS:
        await callback.answer(texts.STALE_BUTTON)
        return
    await callback.answer()
    await clear_markup(callback)
    await state.update_data(gender=value)
    await ask_step("looking_for", Ctx(bot, callback.from_user.id, state, session, photo_storage, app_settings))


@router.callback_query(RegStates.looking_for, F.data.startswith("reg:look:"))
async def on_looking_for(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    value = (callback.data or "").split(":")[2]
    if value not in texts.LOOKING_LABELS:
        await callback.answer(texts.STALE_BUTTON)
        return
    await callback.answer()
    await clear_markup(callback)
    await state.update_data(looking_for=value)
    await ask_step("nickname", Ctx(bot, callback.from_user.id, state, session, photo_storage, app_settings))


@router.message(
    StateFilter(RegStates.nickname, RegStates.age, RegStates.group, RegStates.description), F.text
)
async def on_text_step(
    message: Message,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    step = _current_step(await state.get_state())
    if step not in TEXT_STEPS or message.from_user is None or message.text is None:
        return
    key, validate, next_step = TEXT_STEPS[step]
    try:
        value = validate(message.text, app_settings)
    except ValidationError as error:
        await message.answer(f"{error}\nПопробуй ещё раз.")
        return
    await state.update_data(**{key: value})
    await ask_step(next_step, Ctx(bot, message.from_user.id, state, session, photo_storage, app_settings))


@router.message(StateFilter(RegStates.nickname, RegStates.age, RegStates.group, RegStates.description))
async def on_text_step_not_text(message: Message) -> None:
    await message.answer(texts.NEED_TEXT)


@router.callback_query(RegStates.description, F.data == "reg:skip")
async def on_skip_description(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    await callback.answer()
    await clear_markup(callback)
    await state.update_data(description=None)
    await ask_step("photos", Ctx(bot, callback.from_user.id, state, session, photo_storage, app_settings))


@router.message(RegStates.photos, F.photo)
async def on_photo(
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
    markup = keyboards.reg_photos_kb(True) if result.ok else None
    await message.answer(result.text, reply_markup=markup)


@router.message(RegStates.photos)
async def on_photo_not_photo(message: Message) -> None:
    await message.answer(texts.PHOTO_NOT_A_PHOTO)


@router.callback_query(RegStates.photos, F.data == "reg:photos_done")
async def on_photos_done(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    user_id = callback.from_user.id
    if not await photos_service.list_photos(session, user_id):
        await callback.answer(texts.PHOTOS_NEED_ONE, show_alert=True)
        return
    await callback.answer()
    await clear_markup(callback)
    await ask_step("confirm", Ctx(bot, user_id, state, session, photo_storage, app_settings))


@router.callback_query(RegStates.confirm, F.data == "reg:redo")
async def on_redo(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    await callback.answer()
    await clear_markup(callback)
    await ask_step("gender", Ctx(bot, callback.from_user.id, state, session, photo_storage, app_settings))


@router.callback_query(RegStates.confirm, F.data == "reg:confirm")
async def on_confirm(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    user_role: str,
    redis: Redis,
    app_settings: dict[str, Any],
) -> None:
    user = callback.from_user
    # Без юзернейма с человеком не связаться. Берём его из самого нажатия кнопки,
    # поэтому «Проверить» увидит юзернейм, заданный уже после предпросмотра
    if not user.username:
        await callback.answer()
        await bot.send_message(
            user.id, texts.NEED_USERNAME, reply_markup=keyboards.reg_confirm_kb(retry_username=True)
        )
        return

    data = await state.get_data()
    photos = await photos_service.list_photos(session, user.id)
    if not all(key in data for key in REQUIRED) or not photos:
        await callback.answer()
        await state.clear()
        await bot.send_message(user.id, texts.REG_LOST)
        return

    pending = bool(await redis.get(f"photo_manual_review:{user.id}"))
    # Реклама и продажи в тексте анкеты: такая анкета уходит на проверку модератору
    ad_reasons = (
        find_ads(data["nickname"], data["group"], data.get("description"))
        if app_settings["AD_FILTER_ENABLED"]
        else []
    )
    pending = pending or bool(ad_reasons)
    await profiles_service.finalize_registration(
        session,
        user.id,
        gender=data["gender"],
        looking_for=data["looking_for"],
        nickname=data["nickname"],
        age=data["age"],
        group=data["group"],
        description=data.get("description"),
        needs_review=pending,
    )
    await add_log(
        session, user.id, "profile_created",
        "manual_review" if pending else "auto_approved",
        "Создана новая анкета; "
        + ("отправлена на ручную модерацию" if pending else "автомодерация пройдена")
        + (f"; в тексте: {', '.join(ad_reasons)}" if ad_reasons else ""),
    )
    await redis.delete(f"photo_manual_review:{user.id}")
    await state.clear()
    await callback.answer()
    await clear_markup(callback)
    # Автомодерация пропустила фото: анкета одобрена сразу. Иначе ждёт модератора.
    await bot.send_message(
        user.id,
        texts.REG_PENDING if pending else texts.REG_DONE,
        reply_markup=keyboards.main_menu(user_role),
    )


@router.callback_query(StateFilter(RegStates), F.data == "reg:back")
async def on_back(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    session: AsyncSession,
    photo_storage: PhotoStorage,
    app_settings: dict,
) -> None:
    step = _current_step(await state.get_state())
    if step not in STEPS or STEPS.index(step) == 0:
        await callback.answer()
        return
    await callback.answer()
    await clear_markup(callback)
    previous = STEPS[STEPS.index(step) - 1]
    await ask_step(previous, Ctx(bot, callback.from_user.id, state, session, photo_storage, app_settings))
