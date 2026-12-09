import pytest

from app.bot import callbacks
from app.core.rules import is_deliverable, is_match
from app.services.ordering import interleave


# --- матч (таблица из раздела 5.2 ТЗ) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (6, 6, True),
        (10, 7, True),
        (6, 5, False),  # одна оценка ниже порога
        (5, 9, False),
        (3, 4, False),
        (9, None, False),  # ответа нет
        (None, None, False),
    ],
)
def test_match_with_default_threshold(a, b, expected):
    assert is_match(a, b, 6) is expected


def test_match_follows_configured_threshold():
    assert is_match(4, 4, 4) is True
    assert is_match(9, 9, 10) is False


def test_deliverable_rules():
    assert is_deliverable(1, 1, muted=False)
    assert not is_deliverable(1, 1, muted=True)  # из теневого бана не доставляем
    assert not is_deliverable(3, 5, muted=False)  # ниже NOTIFY_MIN_SCORE
    assert is_deliverable(5, 5, muted=False)


# --- порядок ленты ----------------------------------------------------------------------------


def test_waiting_profiles_take_every_third_slot():
    assert interleave([1, 2, 3, 4, 5, 6], [90, 91]) == [1, 2, 90, 3, 4, 91, 5, 6]


def test_without_waiting_order_is_kept():
    assert interleave([1, 2, 3], []) == [1, 2, 3]


def test_only_waiting_profiles():
    assert interleave([], [7, 8, 9]) == [7, 8, 9]


def test_waiting_are_not_duplicated_from_base():
    result = interleave([1, 90, 2, 3], [90])
    assert result.count(90) == 1
    assert sorted(result) == [1, 2, 3, 90]


def test_leftover_waiting_follow_after_base_runs_out():
    assert interleave([1], [90, 91, 92]) == [1, 90, 91, 92]


def test_duplicates_inside_inputs_are_removed():
    assert interleave([1, 1, 2], [9, 9]) == [1, 2, 9]


# --- callback_data ----------------------------------------------------------------------------


def test_callback_roundtrip():
    assert callbacks.parse_rate(callbacks.rate_data(123456789, 10, "f")) == (123456789, 10, "f")
    assert callbacks.parse_rate(callbacks.rate_data(5, 1, "n")) == (5, 1, "n")
    assert callbacks.parse_skip(callbacks.skip_data(77, "i")) == (77, "i")
    assert callbacks.parse_nav(callbacks.nav_data(77, 2, "f")) == (77, 2, "f")


@pytest.mark.parametrize(
    "data", [None, "", "r:1:0:f", "r:1:11:f", "r:1:5:x", "r:x:5:f", "r:1:5", "r:1:5:f:extra", "r:-1:5:f"]
)
def test_bad_rate_data_is_rejected(data):
    assert callbacks.parse_rate(data) is None


def test_callback_data_fits_telegram_limit():
    # id в Telegram до 52 бит, это 16 цифр; самое длинное значение — с оценкой 10
    longest = callbacks.rate_data(9_999_999_999_999_999, 10, "f")
    assert len(longest.encode()) <= 64
    assert len(callbacks.nav_data(9_999_999_999_999_999, 3, "f").encode()) <= 64


def test_rate_pattern_matches_parse():
    import re

    for score in range(1, 11):
        assert re.match(callbacks.RATE_PATTERN, callbacks.rate_data(1, score, "f"))
    assert not re.match(callbacks.RATE_PATTERN, "r:1:11:f")


def test_new_callbacks_roundtrip():
    assert callbacks.parse_open(callbacks.open_data(55, "n")) == (55, "n")
    assert callbacks.parse_open(callbacks.open_data(55, "m")) == (55, "m")
    assert callbacks.parse_open("ov:55:f") is None
    assert callbacks.parse_match(callbacks.match_data(77)) == 77
    assert callbacks.parse_match("mt:abc") is None
    assert callbacks.parse_nav(callbacks.nav_data(77, 1, "m")) == (77, 1, "m")
    assert len(callbacks.open_data(9_999_999_999_999_999, "n").encode()) <= 64


def test_points_word():
    from app.bot.texts import points_word

    assert [points_word(n) for n in (1, 2, 4, 5, 6, 10)] == [
        "балл", "балла", "балла", "баллов", "баллов", "баллов",
    ]
