from app.core.photo_check import parse_moderation


def test_clean_photo_passes():
    data = {"results": [{"flagged": False, "categories": {"sexual": False, "violence": False}}]}
    result = parse_moderation(data)
    assert not result.manual_review
    assert result.categories == ()


def test_flagged_photo_goes_to_manual_review_with_reasons():
    data = {"results": [{"flagged": True, "categories": {"sexual": True, "violence": False}}]}
    result = parse_moderation(data)
    assert result.manual_review
    assert result.categories == ("сексуальный контент",)
    assert "сексуальный контент" in result.reason


def test_flag_without_known_category_still_reviewed():
    result = parse_moderation({"results": [{"flagged": True, "categories": {}}]})
    assert result.manual_review
    assert result.reason == "Сработал флаг модерации"


def test_unknown_category_keeps_raw_name():
    data = {"results": [{"flagged": False, "categories": {"new/category": True}}]}
    assert parse_moderation(data).categories == ("new/category",)
