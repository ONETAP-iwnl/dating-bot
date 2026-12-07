import pytest

from app.core.roles import Role, has_role


@pytest.mark.parametrize(
    ("actual", "required", "expected"),
    [
        ("user", "user", True),
        ("user", "moderator", False),
        ("user", "admin", False),
        ("moderator", "user", True),
        ("moderator", "moderator", True),
        ("moderator", "admin", False),
        ("admin", "user", True),
        ("admin", "moderator", True),
        ("admin", "admin", True),
    ],
)
def test_role_hierarchy(actual, required, expected):
    assert has_role(actual, required) is expected


def test_enum_values_accepted():
    assert has_role(Role.ADMIN, Role.MODERATOR)


def test_unknown_role_has_no_rights():
    assert has_role("superuser", "user") is False
    assert has_role("", "user") is False
