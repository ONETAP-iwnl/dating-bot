"""Админ-панель: /admin и кнопка «Админ-панель» (раздел 7 ТЗ). Доступ только для роли admin."""

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.services import support as support_service

router = Router(name="admin_menu")


@router.message(Command("admin"))
@router.message(F.text == texts.BTN_ADMIN)
async def cmd_admin(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    tickets = await support_service.count_waiting(session)
    await message.answer(texts.ADMIN_MENU, reply_markup=keyboards.admin_menu_kb(tickets))


@router.callback_query(F.data == "ad:menu")
async def on_menu(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    await state.clear()
    await callback.answer()
    tickets = await support_service.count_waiting(session)
    await bot.send_message(
        callback.from_user.id, texts.ADMIN_MENU, reply_markup=keyboards.admin_menu_kb(tickets)
    )
