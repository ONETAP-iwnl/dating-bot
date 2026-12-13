"""Сообщение пользователю от модератора или админа (в одну сторону).

mw:{id} — кнопка «✉️ Написать» под анкетой; mw:x — отмена. Доступ закрыт RoleFilter роутера.
Пользователь получает уведомление «Вам пришло сообщение от модератора» с кнопкой «Прочитать».
"""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.bot.states import ModStates
from app.services import staff_messages as staff_messages_service
from app.services.moderation import ModerationError
from app.services.validation import ValidationError

router = Router(name="moderator_write")

CANCEL = "mw:x"


def _cancel_kb():
    return keyboards.kb([(texts.WRITE_CANCEL, CANCEL)])


@router.callback_query(F.data.regexp(r"^mw:\d+$"))
async def on_write(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    target_id = int((callback.data or "").split(":")[1])
    if target_id == callback.from_user.id:
        await callback.answer("Нельзя написать самому себе.", show_alert=True)
        return
    await state.set_state(ModStates.write)
    await state.update_data(write_to=target_id)
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        texts.MOD_WRITE_PROMPT.format(limit=staff_messages_service.MAX_LENGTH),
        reply_markup=_cancel_kb(),
    )


@router.callback_query(F.data == CANCEL)
async def on_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer(texts.MOD_WRITE_CANCELLED)
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except Exception:  # сообщение уже удалено
            pass


@router.message(ModStates.write, F.text)
async def on_text(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    data = await state.get_data()
    target_id = data.get("write_to")
    if target_id is None or message.from_user is None:
        await state.clear()
        return
    try:
        await staff_messages_service.send(
            session, message.from_user.id, int(target_id), message.text or ""
        )
    except (ValidationError, ModerationError) as error:
        await message.answer(f"{error}\nНапишите ещё раз или нажмите «Отмена».", reply_markup=_cancel_kb())
        return
    await state.clear()
    await message.answer(texts.MOD_WRITE_SENT, reply_markup=keyboards.back_to_menu_kb())


@router.message(ModStates.write)
async def on_not_text(message: Message) -> None:
    await message.answer(texts.WRITE_NEED_TEXT, reply_markup=_cancel_kb())
