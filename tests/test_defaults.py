import pytest

from app.core.defaults import SETTINGS, defaults


def test_defaults_match_spec():
    values = defaults()
    assert values["MATCH_THRESHOLD"] == 6
    assert values["NOTIFY_MIN_SCORE"] == 1
    assert values["MIN_AGE"] == 18
    assert values["MAX_PHOTOS"] == 3
    assert values["DESCRIPTION_MAX"] == 500
    assert values["REVEAL_USERNAME_ON_INCOMING"] is True
    assert values["PREMODERATION"] is False
    assert values["COMPLAINTS_DAILY_LIMIT"] == 10
    assert values["AUTO_HIDE_COMPLAINTS"] == 5


def test_every_default_passes_its_own_validation():
    for key, spec in SETTINGS.items():
        assert spec.validate(spec.default) == spec.default, key


def test_int_range_is_enforced():
    spec = SETTINGS["MATCH_THRESHOLD"]
    assert spec.validate("7") == 7
    with pytest.raises(ValueError):
        spec.validate(0)
    with pytest.raises(ValueError):
        spec.validate(11)
    with pytest.raises(ValueError):
        spec.validate("abc")


def test_bool_parsing():
    spec = SETTINGS["PREMODERATION"]
    assert spec.validate("true") is True
    assert spec.validate("0") is False
    assert spec.validate(True) is True
    with pytest.raises(ValueError):
        spec.validate("maybe")


def test_min_age_cannot_go_below_16():
    with pytest.raises(ValueError):
        SETTINGS["MIN_AGE"].validate(14)
