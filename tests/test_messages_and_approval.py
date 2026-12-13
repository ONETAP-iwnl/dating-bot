import pytest

from app.bot import callbacks
from app.bot.captions import card_caption, clip_escaped, esc
from app.services.validation import ValidationError, validate_message


def test_write_callbacks_roundtrip():
    data = callbacks.write_data(123, "f")
    assert callbacks.parse_write(data) == (123, "f")
    assert callbacks.parse_write("w:5:m") is None  # у матча кнопки «Написать» нет
    assert callbacks.parse_write("w:abc:f") is None
    assert len(data.encode()) <= 64


def test_pager_callbacks_roundtrip():
    data = callbacks.pager_data(42, "n")
    assert callbacks.parse_pager(data) == (42, "n")
    assert callbacks.parse_pager("iw:42:x") is None


def test_staff_read_callbacks():
    assert callbacks.parse_staff_read(callbacks.staff_read_data(7)) == 7
    assert callbacks.parse_staff_read("sm:") is None
    assert callbacks.parse_staff_read("sm:1:2") is None


def test_skip_button_still_parses_old_data_but_has_no_handler_pattern_clash():
    # Старые карточки с кнопкой «Пропустить» не должны ломать разбор других форматов
    assert callbacks.parse_rate("s:1:f") is None
    assert callbacks.parse_write("s:1:f") is None


@pytest.mark.parametrize("bad", ["", "   ", "см. https://example.com", "пиши @nick", "a" * 201])
def test_validate_message_rejects(bad):
    with pytest.raises(ValidationError):
        validate_message(bad, 200)


def test_validate_message_ok():
    assert validate_message("  Привет!\n\n\n\nКак дела?  ", 200) == "Привет!\n\nКак дела?"


def test_clip_escaped_fits_limit():
    nasty = "&<>" * 200
    clipped = clip_escaped(nasty, 250)
    assert len(clipped) <= 250
    assert clipped.endswith("…")
    assert clip_escaped("коротко", 250) == "коротко"
    assert clip_escaped("a&b", 250) == esc("a&b")


def test_caption_with_message_footer_fits_telegram_limit():
    note = clip_escaped("&<>" * 200, 250)
    footer = f"⭐ <b>Тебя оценили на 7 из 10</b>\n💌 <b>Сообщение:</b> <i>{note}</i>"
    caption = card_caption("&" * 32, 20, "<" * 32, "текст " * 300, footer)
    assert len(caption) <= 1024
