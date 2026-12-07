from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

router = Router(name="user_start")


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    # Этап 1: здесь начнётся регистрация анкеты (подтверждение 18+, пол, ник, возраст...)
    await message.answer(
        "Привет! Бот запускается. Регистрация анкеты появится на следующем этапе разработки."
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "Команды:\n"
        "/start — начать\n"
        "/profile — моя анкета\n"
        "/pause — скрыть или вернуть анкету\n"
        "/delete — удалить анкету\n"
        "/cancel — отменить текущее действие"
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Действие отменено.")
