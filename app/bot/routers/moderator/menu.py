"""Меню модерации: /mod и кнопка «Модерация» (раздел 6.2 ТЗ)."""

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.services import moderation as moderation_service
from app.services import support as support_service

router = Router(name="moderator_menu")


async def send_menu(bot: Bot, session: AsyncSession, moderator_id: int) -> None:
    complaints = await moderation_service.count_complaint_targets(session, moderator_id)
    reviews = await moderation_service.count_reviews(session)
    banned = await moderation_service.count_banned(session)
    tickets = await support_service.count_waiting(session)
    await bot.send_message(
        moderator_id,
        texts.MOD_MENU,
        reply_markup=keyboards.mod_menu_kb(complaints, reviews, banned, tickets),
    )


@router.message(Command("mod"))
@router.message(F.text == texts.BTN_MOD)
async def cmd_mod(message: Message, state: FSMContext, bot: Bot, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    await state.clear()
    await send_menu(bot, session, message.from_user.id)
