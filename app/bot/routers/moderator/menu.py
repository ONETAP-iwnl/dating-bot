from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

router = Router(name="moderator_menu")


@router.message(Command("mod"))
async def cmd_mod(message: Message) -> None:
    # Этап 3: очередь жалоб, проверка анкет, теневой бан
    await message.answer("Меню модерации появится на этапе 3.")
