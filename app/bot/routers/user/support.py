"""Тех. поддержка для человека: создать обращение, дописать, закрыть, открыть переписку.

Сотрудники отвечают в routers/moderator/support.py. Ответ приходит уведомлением с кнопкой.
"""

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import callbacks, keyboards, texts
from app.bot.states import SupportStates
from app.bot.support_view import render_ticket
from app.core import support_rules
from app.services import support as support_service

router = Router(name="user_support")


async def _send_menu(bot: Bot, session: AsyncSession, user_id: int) -> None:
    active = await support_service.count_active(session, user_id)
    await bot.send_message(
        user_id, texts.SUPPORT_MENU, reply_markup=keyboards.support_menu_kb(active)
    )


async def _send_ticket(bot: Bot, session: AsyncSession, user_id: int, ticket) -> None:
    await bot.send_message(
        user_id,
        await render_ticket(session, ticket, staff=False),
        reply_markup=keyboards.ticket_kb(ticket.id, ticket.status),
    )


@router.message(F.text == texts.BTN_SUPPORT)
async def btn_support(
    message: Message, state: FSMContext, bot: Bot, session: AsyncSession
) -> None:
    if message.from_user is None:
        return
    await state.clear()
    await _send_menu(bot, session, message.from_user.id)


@router.callback_query(F.data == callbacks.SUPPORT_NEW)
async def on_new(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    user_id = callback.from_user.id
    if await support_service.count_active(session, user_id) >= support_rules.MAX_ACTIVE:
        await callback.answer(
            f"Уже {support_rules.MAX_ACTIVE} незакрытых обращения. Закрой одно или дождись ответа.",
            show_alert=True,
        )
        return
    await state.set_state(SupportStates.new)
    await callback.answer()
    await bot.send_message(
        user_id,
        texts.SUPPORT_ASK.format(limit=support_rules.MAX_LENGTH),
        reply_markup=keyboards.support_cancel_kb(),
    )


@router.callback_query(F.data == callbacks.SUPPORT_CANCEL)
async def on_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer(texts.SUPPORT_CANCELLED)
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass


@router.message(SupportStates.new, F.text)
async def on_new_text(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    try:
        ticket = await support_service.create(session, message.from_user.id, message.text or "")
    except support_service.SupportError as error:
        await message.answer(
            f"{error}\nНапиши ещё раз или нажми «Отмена».", reply_markup=keyboards.support_cancel_kb()
        )
        return
    await state.clear()
    await message.answer(texts.SUPPORT_CREATED.format(id=ticket.id))


@router.message(SupportStates.new)
@router.message(SupportStates.reply)
async def on_not_text(message: Message) -> None:
    await message.answer(texts.SUPPORT_NEED_TEXT, reply_markup=keyboards.support_cancel_kb())


@router.callback_query(F.data == callbacks.SUPPORT_LIST)
async def on_list(callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    await callback.answer()
    user_id = callback.from_user.id
    tickets = await support_service.list_user_tickets(session, user_id)
    if not tickets:
        await bot.send_message(
            user_id, texts.SUPPORT_LIST_EMPTY, reply_markup=keyboards.support_menu_kb(0)
        )
        return
    rows = [(ticket.id, ticket.status, ticket.subject) for ticket in tickets]
    await bot.send_message(
        user_id, texts.SUPPORT_LIST_HEADER, reply_markup=keyboards.tickets_kb(rows)
    )


@router.callback_query(F.data.regexp(callbacks.TICKET_OPEN_PATTERN))
async def on_open(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    ticket_id = callbacks.parse_ticket_open(callback.data)
    user_id = callback.from_user.id
    ticket = (
        await support_service.get_user_ticket(session, user_id, ticket_id) if ticket_id else None
    )
    if ticket is None:
        await callback.answer(texts.SUPPORT_NOT_FOUND, show_alert=True)
        return
    await state.clear()
    await callback.answer()
    await _send_ticket(bot, session, user_id, ticket)


@router.callback_query(F.data.regexp(callbacks.TICKET_REPLY_PATTERN))
async def on_reply_request(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    ticket_id = callbacks.parse_ticket_reply(callback.data)
    user_id = callback.from_user.id
    ticket = (
        await support_service.get_user_ticket(session, user_id, ticket_id) if ticket_id else None
    )
    if ticket is None or not support_rules.can_user_write(ticket.status):
        await callback.answer(texts.SUPPORT_NOT_FOUND, show_alert=True)
        return
    await state.set_state(SupportStates.reply)
    await state.update_data(ticket_id=ticket.id)
    await callback.answer()
    await bot.send_message(
        user_id,
        texts.SUPPORT_ASK_REPLY.format(id=ticket.id, limit=support_rules.MAX_LENGTH),
        reply_markup=keyboards.support_cancel_kb(),
    )


@router.message(SupportStates.reply, F.text)
async def on_reply_text(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    ticket_id = (await state.get_data()).get("ticket_id")
    if ticket_id is None:
        await state.clear()
        return
    try:
        ticket = await support_service.user_reply(
            session, message.from_user.id, int(ticket_id), message.text or ""
        )
    except support_service.SupportError as error:
        await message.answer(
            f"{error}\nНапиши ещё раз или нажми «Отмена».", reply_markup=keyboards.support_cancel_kb()
        )
        return
    await state.clear()
    await message.answer(texts.SUPPORT_REPLY_SENT.format(id=ticket.id))


@router.callback_query(F.data.regexp(callbacks.TICKET_CLOSE_PATTERN))
async def on_close(callback: CallbackQuery, bot: Bot, session: AsyncSession) -> None:
    ticket_id = callbacks.parse_ticket_close(callback.data)
    if ticket_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    try:
        await support_service.close(session, callback.from_user.id, ticket_id, by_staff=False)
    except support_service.SupportError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await callback.answer(texts.SUPPORT_CLOSED_OK.format(id=ticket_id))
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass
