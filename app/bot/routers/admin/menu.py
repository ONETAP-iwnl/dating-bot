from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

router = Router(name="admin_menu")


@router.message(Command("admin"))
async def cmd_admin(message: Message, user_role: str) -> None:
    # Этап 4: статистика, модераторы, настройки, поиск анкеты
    await message.answer(f"Админ-панель появится на этапе 4. Ваша роль: {user_role}.")
