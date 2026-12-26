from datetime import UTC, datetime, timedelta

import pytest

from app.bot import callbacks
from app.core import feed_cycle, support_rules as rules
from app.core.defaults import SETTINGS

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def test_is_due_and_remaining():
    t = NOW - timedelta(hours=8)
    assert feed_cycle.is_due(t, NOW, 8)
    assert not feed_cycle.is_due(NOW - timedelta(hours=7, minutes=59), NOW, 8)
    assert not feed_cycle.is_due(None, NOW, 8)
    assert feed_cycle.remaining(NOW, NOW, 8) == timedelta(hours=8)
    assert feed_cycle.remaining(NOW - timedelta(hours=9), NOW, 8) == timedelta(0)


@pytest.mark.parametrize(
    "delta,text",
    [
        (timedelta(hours=8), "8 ч"),
        (timedelta(hours=5, minutes=20), "5 ч 20 мин"),
        (timedelta(minutes=40), "40 мин"),
        (timedelta(seconds=10), "1 мин"),
        (timedelta(0), "меньше минуты"),
    ],
)
def test_format_wait(delta, text):
    assert feed_cycle.format_wait(delta) == text


def test_can_rerate():
    reset = NOW
    assert feed_cycle.can_rerate("rate", NOW - timedelta(hours=1), reset)
    assert not feed_cycle.can_rerate("rate", NOW + timedelta(minutes=1), reset)  # уже в этом круге
    assert not feed_cycle.can_rerate("skip", NOW - timedelta(hours=1), reset)  # жалоба
    assert not feed_cycle.can_rerate("rate", NOW - timedelta(hours=1), None)


def test_reset_setting():
    assert SETTINGS["FEED_RESET_HOURS"].validate("8") == 8
    with pytest.raises(ValueError):
        SETTINGS["FEED_RESET_HOURS"].validate(0)


def test_ticket_status_flow():
    assert rules.status_after_user_message("answered") == "open"
    assert rules.status_after_staff_message("open") == "answered"
    assert rules.status_after_user_message("closed") == "closed"
    assert not rules.can_user_write("closed")
    assert rules.should_notify_staff("answered") and not rules.should_notify_staff("open")


def test_clean_text_and_subject():
    assert rules.clean_text("  привет \r\n мир  ") == "привет\n мир"
    with pytest.raises(rules.SupportTextError):
        rules.clean_text("   ")
    with pytest.raises(rules.SupportTextError):
        rules.clean_text("a" * 1001)
    assert len(rules.make_subject("слово " * 50)) <= rules.SUBJECT_MAX


def test_format_thread_escapes_and_fits():
    text = rules.format_thread(1, "x", "<b>", [(False, "<script>"), (True, "ok")], False)
    assert "<script>" not in text and "&lt;script&gt;" in text
    big = [(i % 2 == 0, "&" * 1000) for i in range(20)]
    assert len(rules.format_thread(1, "x", "s", big, True)) <= 4096


def test_ticket_callbacks():
    assert callbacks.parse_ticket_open(callbacks.ticket_open_data(5)) == 5
    assert callbacks.parse_ticket_reply("tr:9") == 9
    assert callbacks.parse_ticket_close("tc:x") is None
    assert callbacks.parse_queue(callbacks.queue_data("o", 2)) == ("open", 2)
    assert callbacks.parse_queue("sq:a:0") == ("answered", 0)
    assert callbacks.parse_queue("sq:z:0") is None
    assert callbacks.parse_staff_open("sv:12") == 12
    assert callbacks.parse_staff_reply("sr:x") is None
    assert callbacks.parse_staff_close(callbacks.staff_close_data(3)) == 3
    for data in ("tk:1", "sq:o:99", "sv:1", "sr:1", "sx:1", "ad:bcs:1"):
        assert len(data.encode()) <= 64
