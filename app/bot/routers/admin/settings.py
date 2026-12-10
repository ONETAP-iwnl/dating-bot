"""Настройки из раздела 5.5 ТЗ: просмотр и изменение без перезапуска (кэш 60 секунд)."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards, texts
from app.bot.states import AdminStates
from app.core.defaults import SETTINGS
from app.services.settings import SettingsService

router = Router(name="admin_settings")
KEYS = list(SETTINGS)  # порядок номеров на кнопках


def _show(value) -> str:
    if isinstance(value, bool):
        return "вкл" if value else "выкл"
    return str(value)


async def _send_list(bot: Bot, chat_id: int, settings_service: SettingsService) -> None:
    values = await settings_service.get_all()
    lines = [texts.ADMIN_SETTINGS_HEADER, ""]
    for number, key in enumerate(KEYS, start=1):
        lines.append(f"{number}. {escape(SETTINGS[key].title)}: <b>{_show(values[key])}</b>")
    await bot.send_message(chat_id, "\n".join(lines), reply_markup=keyboards.settings_kb(len(KEYS)))


@router.callback_query(F.data == "ad:set")
async def on_list(
    callback: CallbackQuery, bot: Bot, state: FSMContext, settings_service: SettingsService
) -> None:
    await state.clear()
    await callback.answer()
    await _send_list(bot, callback.from_user.id, settings_service)


@router.callback_query(F.data.regexp(r"^ad:sk:\d+$"))
async def on_select(
    callback: CallbackQuery, bot: Bot, state: FSMContext, settings_service: SettingsService
) -> None:
    index = int((callback.data or "").rsplit(":", 1)[1])
    if index >= len(KEYS):
        await callback.answer(texts.STALE_BUTTON)
        return
    key = KEYS[index]
    spec = SETTINGS[key]
    current = (await settings_service.get_all())[key]
    head = f"<b>{escape(spec.title)}</b>\nСейчас: {_show(current)}"
    await callback.answer()
    if isinstance(spec.default, bool):
        await bot.send_message(callback.from_user.id, head, reply_markup=keyboards.setting_bool_kb(index))
        return
    await state.set_state(AdminStates.setting)
    await state.update_data(key=key)
    prompt = texts.ADMIN_SETTING_PROMPT.format(min=spec.min, max=spec.max)
    await bot.send_message(
        callback.from_user.id, f"{head}\n\n{prompt}", reply_markup=keyboards.setting_int_kb()
    )


@router.callback_query(F.data.regexp(r"^ad:sb:\d+:[01]$"))
async def on_bool(
    callback: CallbackQuery, bot: Bot, settings_service: SettingsService
) -> None:
    _, _, raw_index, flag = (callback.data or "").split(":")
    index = int(raw_index)
    if index >= len(KEYS):
        await callback.answer(texts.STALE_BUTTON)
        return
    key = KEYS[index]
    value = await settings_service.set(key, flag == "1", callback.from_user.id)
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        texts.ADMIN_SETTING_SAVED.format(title=escape(SETTINGS[key].title), value=_show(value)),
    )
    await _send_list(bot, callback.from_user.id, settings_service)


@router.message(AdminStates.setting, F.text)
async def on_value(
    message: Message, bot: Bot, state: FSMContext, settings_service: SettingsService
) -> None:
    if message.from_user is None or message.text is None:
        return
    key = (await state.get_data()).get("key")
    if key not in SETTINGS:
        await state.clear()
        return
    try:
        value = await settings_service.set(key, message.text.strip(), message.from_user.id)
    except ValueError as error:
        await message.answer(texts.ADMIN_SETTING_BAD.format(error=error))
        return
    await state.clear()
    await message.answer(
        texts.ADMIN_SETTING_SAVED.format(title=escape(SETTINGS[key].title), value=_show(value))
    )
    await _send_list(bot, message.from_user.id, settings_service)
