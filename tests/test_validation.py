import pytest

from app.services.validation import (
    ValidationError,
    normalize_group,
    validate_age,
    validate_description,
    validate_group,
    validate_nickname,
)


@pytest.mark.parametrize("raw", ["Аня", "  Вася   Пупкин ", "Max_99", "a.b-c", "Ян"])
def test_nickname_ok(raw):
    assert validate_nickname(raw) == " ".join(raw.split())


@pytest.mark.parametrize(
    "raw",
    ["", "А", "x" * 33, "@vasya", "t.me/vasya", "vasya.ru", "http://x", "<b>Аня</b>", "A&B", "Аня 😀"],
)
def test_nickname_rejected(raw):
    with pytest.raises(ValidationError):
        validate_nickname(raw)


@pytest.mark.parametrize(("raw", "expected"), [("18", 18), (" 25 ", 25), ("99", 99)])
def test_age_ok(raw, expected):
    assert validate_age(raw, 18) == expected


@pytest.mark.parametrize("raw", ["17", "100", "abc", "", "18.5", "-20", "1" * 10, "²"])
def test_age_rejected(raw):
    with pytest.raises(ValidationError):
        validate_age(raw, 18)


def test_age_respects_configured_minimum():
    assert validate_age("16", 16) == 16
    with pytest.raises(ValidationError):
        validate_age("17", 21)


@pytest.mark.parametrize("raw", ["ИС-21", "10 Б", "ПИ/21 (2)", "№5"])
def test_group_ok(raw):
    assert validate_group(raw) == raw


@pytest.mark.parametrize("raw", ["", "x" * 33, "@group", "my.site.com", "<script>"])
def test_group_rejected(raw):
    with pytest.raises(ValidationError):
        validate_group(raw)


def test_description_keeps_newlines_but_collapses_blank_lines():
    assert validate_description("Привет\n\n\n\nКак дела?", 500) == "Привет\n\nКак дела?"


def test_description_limits():
    assert validate_description("а" * 500, 500)
    with pytest.raises(ValidationError):
        validate_description("а" * 501, 500)
    with pytest.raises(ValidationError):
        validate_description("   \n  ", 500)


@pytest.mark.parametrize(
    "raw", ["пиши в @vasya", "мой сайт https://x.com", "t.me/vasya", "тут vk.ru", "a\x00b"]
)
def test_description_rejects_links_mentions_and_control_chars(raw):
    with pytest.raises(ValidationError):
        validate_description(raw, 500)


def test_description_allows_normal_punctuation_and_email_like_text_without_tld_list():
    assert validate_description("Люблю кофе, книги и походы :) Мне 20 лет!", 500)


def test_normalize_group():
    assert normalize_group("  ИС-21  ") == normalize_group("ис-21")
    assert normalize_group("10  Б") == "10 б"
