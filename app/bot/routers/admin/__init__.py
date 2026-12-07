from aiogram import Router

from app.bot.filters import RoleFilter
from app.core.roles import Role

router = Router(name="admin")
router.message.filter(RoleFilter(Role.ADMIN))
router.callback_query.filter(RoleFilter(Role.ADMIN))

from app.bot.routers.admin import menu  # noqa: E402

router.include_router(menu.router)
