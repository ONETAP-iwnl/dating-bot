"""Роли и их иерархия (раздел 3 ТЗ). Модуль без внешних зависимостей."""

from enum import StrEnum


class Role(StrEnum):
    USER = "user"
    MODERATOR = "moderator"
    ADMIN = "admin"


_RANK = {Role.USER: 0, Role.MODERATOR: 1, Role.ADMIN: 2}


def has_role(actual: str | Role, required: str | Role) -> bool:
    """Роли вложены: админ может всё, что модератор, модератор — всё, что пользователь.

    Неизвестная роль считается отсутствием прав.
    """
    try:
        return _RANK[Role(actual)] >= _RANK[Role(required)]
    except ValueError:
        return False
