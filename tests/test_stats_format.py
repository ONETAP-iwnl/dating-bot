from app.core.stats_format import format_stats, human_bytes, human_duration, pct


def test_pct():
    assert pct(1, 4) == "25%"
    assert pct(0, 0) == "—"
    assert pct(None, 5) == "0%"


def test_human_bytes():
    assert human_bytes(500) == "500 Б"
    assert human_bytes(2048) == "2.0 КБ"
    assert human_bytes(5 * 1024**3) == "5.0 ГБ"
    assert human_bytes(None) == "0 Б"


def test_human_duration():
    assert human_duration(None) == "—"
    assert human_duration(45) == "45 с"
    assert human_duration(600) == "10 мин"
    assert human_duration(3 * 3600 + 120) == "3 ч 2 мин"
    assert human_duration(3 * 86400) == "3 дн 0 ч"


def _sample():
    return {
        "period": "w",
        "built_at": "2026-12-10T10:00:00",
        "users": {
            "total": 10, "new": 3, "dau": 4, "wau": 6, "mau": 9, "with_profile": 8, "paused": 1,
            "blocked_bot": 0, "genders": {"male": 4, "female": 4},
            "ages": {"18–20": 3, "21–23": 3, "24–27": 1, "28+": 1},
            "top_groups": [["ИС-21", 3], ["<b>", 1]],
        },
        "ratings": {
            "rates": 20, "skips": 5, "average": 6.55, "distribution": {"6": 4, "10": 2},
            "matches": 2, "answered": 5, "real_total": 20,
        },
        "moderation": {
            "by_status": {"new": 1, "dismissed": 3, "resolved_banned": 1},
            "avg_seconds": 125.0, "banned_total": 2,
            "moderators": [[1, "mod<x>", 4, 60.0], [2, None, 1, None]],
        },
        "infra": {"photos": 12, "photo_bytes": 1500000, "db_bytes": 9000000, "delivery_errors_24h": 0},
    }


def test_format_stats_has_all_sections_and_escapes_html():
    text = format_stats(_sample())
    for part in ("Статистика: 7 дней", "Пользователи", "Оценки", "Модерация", "Инфраструктура"):
        assert part in text
    assert "средний балл: 6.55" in text
    assert "«в бан»: 25%" in text
    assert "&lt;b&gt;" in text and "mod&lt;x&gt;" in text


def test_format_stats_empty_database():
    data = _sample()
    data["ratings"].update(rates=0, average=None, distribution={}, matches=0, answered=0, real_total=0)
    data["moderation"].update(by_status={}, avg_seconds=None, moderators=[])
    data["users"].update(genders={}, top_groups=[])
    text = format_stats(data)
    assert "средний балл: —" in text and "Матчей: 0 (—" in text
