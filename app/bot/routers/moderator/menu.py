from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from app.bot import texts

router = Router(name="moderator_menu")


@router.message(Command("mod"))
@router.message(F.text == texts.BTN_MOD)
async def cmd_mod(message: Message) -> None:
    # Этап 3: очередь жалоб, проверка анкет, теневой бан
    await message.answer("Меню модерации появится на этапе 3.")
