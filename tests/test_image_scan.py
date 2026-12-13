from app.core.scan_rules import MANY_WORDS, confident_words, decide


def _data(*pairs):
    return {"text": [p[0] for p in pairs], "conf": [p[1] for p in pairs]}


def test_confident_words_drops_noise():
    data = _data(("ПРОДАМ", "95"), ("ab", "99"), ("xxx", "20"), ("", "-1"), ("123", "99"), ("Привет", "88.5"))
    assert confident_words(data) == ["ПРОДАМ", "Привет"]


def test_confident_words_ignores_bad_conf():
    assert confident_words(_data(("слово", "n/a"), ("слово", None))) == []


def test_decide_qr():
    assert decide(True, []) == ("QR-код на фото",)


def test_decide_ad_text():
    reasons = decide(False, ["ПРОДАМ", "телефон", "недорого"])
    assert len(reasons) == 1 and "реклама" in reasons[0]


def test_decide_many_words_without_ads():
    words = ["когда", "проверил", "почту", "новые", "письма"][:MANY_WORDS]
    assert "много текста" in decide(False, words)[0]


def test_decide_clean_photo():
    assert decide(False, []) == ()
    assert decide(False, ["кофе", "кино"]) == ()  # пара слов на футболке не повод
