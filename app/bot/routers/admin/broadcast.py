"""Рассылка всем пользователям (только админ). Черновик хранится в состоянии FSM до подтверждения."""

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards, texts
from app.bot.states import AdminStates
from app.services import broadcast as broadcast_service
from app.services.validation import ValidationError

router = Router(name="admin_broadcast")

SEND_RATE_PER_MINUTE = 1200  # воркер отправляет около 20 сообщений в секунду


@router.callback_query(F.data == "ad:bc")
async def on_start(callback: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.set_state(AdminStates.broadcast)
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        texts.BROADCAST_ASK.format(limit=broadcast_service.MAX_LENGTH),
        reply_markup=keyboards.broadcast_cancel_kb(),
    )


@router.callback_query(F.data == "ad:bc:x")
async def on_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer(texts.BROADCAST_CANCELLED)
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            pass


@router.message(AdminStates.broadcast, F.text)
async def on_text(message: Message, state: FSMContext, session: AsyncSession) -> None:
    try:
        html_text = broadcast_service.check_text(message.text or "", message.html_text or "")
    except ValidationError as error:
        await message.answer(
            f"{error}\nНапиши ещё раз или нажми «Отмена».",
            reply_markup=keyboards.broadcast_cancel_kb(),
        )
        return
    await state.update_data(html=html_text)
    count = await broadcast_service.audience(session)
    # Сначала само сообщение, как его увидят люди, потом вопрос о подтверждении
    await message.answer(html_text)
    await message.answer(
        texts.BROADCAST_PREVIEW.format(count=count),
        reply_markup=keyboards.broadcast_confirm_kb(count),
    )


@router.message(AdminStates.broadcast)
async def on_not_text(message: Message) -> None:
    await message.answer(texts.BROADCAST_NEED_TEXT, reply_markup=keyboards.broadcast_cancel_kb())


@router.callback_query(F.data == "ad:bc:go")
async def on_send(
    callback: CallbackQuery, bot: Bot, state: FSMContext, session: AsyncSession
) -> None:
    html_text = (await state.get_data()).get("html")
    if not html_text or await state.get_state() != AdminStates.broadcast.state:
        await callback.answer(texts.BROADCAST_STALE, show_alert=True)
        return
    # Состояние сбрасываем до отправки: двойное нажатие не создаст вторую рассылку
    await state.clear()
    broadcast = await broadcast_service.create(session, callback.from_user.id, html_text)
    await callback.answer()
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass
    minutes = max(1, -(-broadcast.total // SEND_RATE_PER_MINUTE))
    await bot.send_message(
        callback.from_user.id,
        texts.BROADCAST_QUEUED.format(id=broadcast.id, total=broadcast.total, minutes=minutes),
        reply_markup=keyboards.broadcast_status_kb(broadcast.id),
    )


@router.callback_query(F.data.regexp(r"^ad:bcs:\d+$"))
async def on_status(callback: CallbackQuery, bot: Bot, session: AsyncSession) -> None:
    broadcast_id = int((callback.data or "").rsplit(":", 1)[1])
    progress = await broadcast_service.progress(session, broadcast_id)
    total = sum(progress.values())
    await callback.answer()
    await bot.send_message(
        callback.from_user.id,
        texts.BROADCAST_STATUS.format(
            id=broadcast_id,
            sent=progress["sent"],
            total=total,
            pending=progress["pending"],
            failed=progress["failed"],
        ),
        reply_markup=keyboards.broadcast_status_kb(broadcast_id),
    )
