from aiogram.filters import Filter

from app.core.roles import Role, has_role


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
