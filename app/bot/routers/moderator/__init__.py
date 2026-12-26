from aiogram import Router

from app.bot.filters import RoleFilter
from app.core.roles import Role

router = Router(name="moderator")
# Фильтр на уровне роутера: ни один хендлер ниже не сработает без роли модератора
router.message.filter(RoleFilter(Role.MODERATOR))
router.callback_query.filter(RoleFilter(Role.MODERATOR))

from app.bot.routers.moderator import menu, queues, support, write  # noqa: E402

router.include_router(menu.router)
router.include_router(queues.router)
router.include_router(write.router)
router.include_router(support.router)
