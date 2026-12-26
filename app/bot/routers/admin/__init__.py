from aiogram import Router

from app.bot.filters import RoleFilter
from app.core.roles import Role

router = Router(name="admin")
router.message.filter(RoleFilter(Role.ADMIN))
router.callback_query.filter(RoleFilter(Role.ADMIN))

from app.bot.routers.admin import broadcast, logs, menu, settings, staff, stats  # noqa: E402

for module in (menu, stats, logs, staff, settings, broadcast):
    router.include_router(module.router)
