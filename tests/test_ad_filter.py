import pytest

from app.core.ad_filter import find_ads, normalize


@pytest.mark.parametrize(
    "text",
    [
        "Люблю кино, походы и вкусный кофе",
        "Учусь на 3 курсе, ИС-21-1, играю на гитаре",
        "Ищу того, с кем можно сходить на концерт",
        "Мне 19, рост 170, люблю собак 🐶",
        "",
    ],
)
def test_normal_profiles_pass(text):
    assert find_ads(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Продам iPhone, недорого", "рекламное слово"),
        ("СКИДКИ на маникюр!", "рекламное слово"),
        ("п р о д а м машину", "рекламное слово"),
        ("Пpoдaм квартиру", "рекламное слово"),  # латинские p, o, a вместо русских
        ("Мой инст: nick", "соцсети"),
        ("пиши в тг", "соцсети"),
        ("Услуги репетитора 1500 руб/час", "рекламное слово"),
        ("всего 500 ₽", "цена"),
        ("звони 8 900 123-45-67", "номер телефона"),
        ("+7(900)1234567", "номер телефона"),
        ("Зарабатывай на крипте", "рекламное слово"),
    ],
)
def test_ads_are_found(text, expected):
    reasons = find_ads(text)
    assert any(expected in reason for reason in reasons), reasons


def test_several_fields_and_dedupe():
    reasons = find_ads("Продам", "скидки", None)
    assert len(reasons) == len(set(reasons))
    assert reasons


def test_normalize_handles_yo_and_zero_width():
    assert normalize("Всё​") == "все"
