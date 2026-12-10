from app.core.health_rules import (
    BACKUP_MAX_AGE_HOURS,
    DISK_LIMIT_PERCENT,
    FAILED_HOUR_LIMIT,
    OUTBOX_STUCK_LIMIT,
    evaluate,
)


def keys(alerts):
    return [a.key for a in alerts]


def test_all_fine():
    assert evaluate(50, 0, 0, 3) == []


def test_unmeasured_values_do_not_alert():
    assert evaluate(None, 0, 0, None) == []


def test_each_alert_fires_above_its_limit_only():
    assert keys(evaluate(DISK_LIMIT_PERCENT, 0, 0, None)) == []
    assert keys(evaluate(DISK_LIMIT_PERCENT + 1, 0, 0, None)) == ["disk"]
    assert keys(evaluate(None, OUTBOX_STUCK_LIMIT, 0, None)) == []
    assert keys(evaluate(None, OUTBOX_STUCK_LIMIT + 1, 0, None)) == ["outbox"]
    assert keys(evaluate(None, 0, FAILED_HOUR_LIMIT + 1, None)) == ["failed"]
    assert keys(evaluate(None, 0, 0, BACKUP_MAX_AGE_HOURS + 1)) == ["backup"]


def test_several_alerts_and_text_has_numbers():
    alerts = evaluate(91.4, 50, 30, 40)
    assert keys(alerts) == ["disk", "outbox", "failed", "backup"]
    assert "91%" in alerts[0].text and "50" in alerts[1].text
