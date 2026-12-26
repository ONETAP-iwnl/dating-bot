"""Тех. поддержка для сотрудников (модератор и админ): очередь обращений, ответ, закрытие.

Доступ закрыт RoleFilter роутера. Человек получает уведомление с кнопкой «Открыть».
"""

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import callbacks, keyboards, texts
from app.bot.states import ModStates
from app.bot.support_view import render_ticket
from app.core import support_rules
from app.services import support as support_service

router = Router(name="moderator_support")

QUEUE_TITLES = {"open": "ждут ответа", "answered": "отвечено, ждём человека"}


@router.callback_query(F.data.regexp(callbacks.QUEUE_PATTERN))
async def on_queue(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    parsed = callbacks.parse_queue(callback.data)
    if parsed is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    status, page = parsed
    await state.clear()
    await callback.answer()
    tickets, total = await support_service.list_queue(session, status, page)
    pages = max(1, -(-total // support_service.PAGE_SIZE))
    if not tickets and page > 0:
        page = pages - 1
        tickets, total = await support_service.list_queue(session, status, page)
    header = texts.SUPPORT_STAFF_HEADER.format(title=QUEUE_TITLES[status], total=total)
    if not tickets:
        header += "\n" + texts.SUPPORT_STAFF_EMPTY
    markup = keyboards.staff_queue_kb(
        [(ticket.id, ticket.subject) for ticket in tickets], status, page, pages
    )
    await bot.send_message(callback.from_user.id, header, reply_markup=markup)


@router.callback_query(F.data.regexp(callbacks.STAFF_OPEN_PATTERN))
async def on_open(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    ticket_id = callbacks.parse_staff_open(callback.data)
    ticket = await support_service.get_ticket(session, ticket_id) if ticket_id else None
    if ticket is None:
        await callback.answer(texts.SUPPORT_NOT_FOUND, show_alert=True)
        return
    await state.clear()
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        await render_ticket(session, ticket, staff=True),
        reply_markup=keyboards.staff_ticket_kb(ticket.id, ticket.status),
    )


@router.callback_query(F.data.regexp(callbacks.STAFF_REPLY_PATTERN))
async def on_reply_request(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    ticket_id = callbacks.parse_staff_reply(callback.data)
    ticket = await support_service.get_ticket(session, ticket_id) if ticket_id else None
    if ticket is None or ticket.status == "closed":
        await callback.answer(texts.SUPPORT_NOT_FOUND, show_alert=True)
        return
    await state.set_state(ModStates.ticket_reply)
    await state.update_data(ticket_id=ticket.id)
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        texts.SUPPORT_STAFF_ASK_REPLY.format(id=ticket.id, limit=support_rules.MAX_LENGTH),
        reply_markup=keyboards.staff_reply_cancel_kb(),
    )


@router.callback_query(F.data == callbacks.STAFF_REPLY_CANCEL)
async def on_reply_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer(texts.SUPPORT_CANCELLED)
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass


@router.message(ModStates.ticket_reply, F.text)
async def on_reply_text(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    ticket_id = (await state.get_data()).get("ticket_id")
    if ticket_id is None:
        await state.clear()
        return
    try:
        ticket = await support_service.staff_reply(
            session, message.from_user.id, int(ticket_id), message.text or ""
        )
    except support_service.SupportError as error:
        await message.answer(
            f"{error}\nНапиши ещё раз или нажми «Отмена».",
            reply_markup=keyboards.staff_reply_cancel_kb(),
        )
        return
    await state.clear()
    await message.answer(
        texts.SUPPORT_STAFF_SENT.format(id=ticket.id),
        reply_markup=keyboards.staff_ticket_kb(ticket.id, ticket.status),
    )


@router.message(ModStates.ticket_reply)
async def on_reply_not_text(message: Message) -> None:
    await message.answer(texts.SUPPORT_NEED_TEXT, reply_markup=keyboards.staff_reply_cancel_kb())


@router.callback_query(F.data.regexp(callbacks.STAFF_CLOSE_PATTERN))
async def on_close(callback: CallbackQuery, bot: Bot, session: AsyncSession) -> None:
    ticket_id = callbacks.parse_staff_close(callback.data)
    if ticket_id is None:
        await callback.answer(texts.STALE_BUTTON)
        return
    try:
        await support_service.close(session, callback.from_user.id, ticket_id, by_staff=True)
    except support_service.SupportError as error:
        await callback.answer(str(error), show_alert=True)
        return
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        texts.SUPPORT_STAFF_CLOSED.format(id=ticket_id),
        reply_markup=keyboards.back_to_menu_kb(),
    )
