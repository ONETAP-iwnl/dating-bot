from aiogram.filters import Filter
from aiogram.types import TelegramObject, User
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.roles import Role, has_role
from app.services import profiles as profiles_service


class RoleFilter(Filter):
    """Пропускает апдейт, только если роль пользователя не ниже требуемой.

    Роль приходит из UserMiddleware (из БД, с кэшем), а не из содержимого кнопок:
    подмена callback_data права не даёт (раздел 11.1 ТЗ).
    Вешается на роутер целиком: router.message.filter(RoleFilter(Role.MODERATOR)).
    """

    def __init__(self, required: Role):
        self.required = required

    async def __call__(self, event, user_role: str = Role.USER.value) -> bool:
        return has_role(user_role, self.required)


class HasProfile(Filter):
    """Пропускает апдейт, только если у пользователя есть готовая анкета.

    Вешается на роутер правки анкеты: устаревшие кнопки и состояния без анкеты
    туда не попадают и уходят в fallback.
    """

    async def __call__(
        self, event: TelegramObject, session: AsyncSession, event_from_user: User | None = None
    ) -> bool:
        if event_from_user is None:
            return False
        return profiles_service.is_ready(
            await profiles_service.get_profile(session, event_from_user.id)
        )
