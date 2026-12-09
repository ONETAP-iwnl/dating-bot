from app.bot import callbacks
from app.core.complaint_rules import COMMENT_MAX, REASON_CODES, REASON_TITLES, clean_comment

# Причины, которые разрешает CHECK в таблице complaints (migrations/versions/0001_initial.py)
DB_REASONS = {"spam", "fake", "abuse", "minor", "other"}


def test_reason_codes_match_database():
    assert set(REASON_CODES.values()) == DB_REASONS
    assert set(REASON_TITLES) == DB_REASONS


def test_clean_comment():
    assert clean_comment(None) is None
    assert clean_comment("   \n ") is None
    assert clean_comment("  много   пробелов \n и перенос ") == "много пробелов и перенос"
    assert len(clean_comment("а" * 1000)) == COMMENT_MAX


def test_complaint_callbacks_roundtrip():
    assert callbacks.parse_complaint(callbacks.complaint_data(55, "f")) == (55, "f")
    assert callbacks.parse_complaint("c:55:x") is None
    for code in REASON_CODES:
        data = callbacks.reason_data(9_999_999_999_999_999, code, "m")
        assert callbacks.parse_reason(data) == (9_999_999_999_999_999, code, "m")
        assert len(data.encode()) <= 64
    assert callbacks.parse_reason("cr:5:zz:f") is None
