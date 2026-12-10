from app.bot.captions import CAPTION_LIMIT, card_caption


def test_basic_caption():
    text = card_caption("Аня", 20, "ИС-21", "Люблю кофе")
    assert text == "✨ <b>Аня</b>, 20\n🎓 <i>ИС-21</i>\n\n💭 <i>Люблю кофе</i>"


def test_html_in_user_text_is_escaped():
    text = card_caption("<b>x</b>", 20, "A&B", "<script>alert(1)</script>")
    assert "<script>" not in text and "&lt;script&gt;" in text
    assert "&amp;" in text


def test_no_description_and_footer():
    text = card_caption("Аня", 20, "ИС-21", None, footer="🟢 Анкета активна")
    assert text.endswith("\n\n🟢 Анкета активна")
    assert "None" not in text


def test_escaping_blowup_is_truncated_under_limit():
    # 500 амперсандов превращаются в 2500 символов после экранирования
    text = card_caption("Аня", 20, "ИС-21", "&" * 500, footer="🟢 Анкета активна")
    assert len(text) <= CAPTION_LIMIT
    assert text.endswith("🟢 Анкета активна")  # футер не потерян
    assert "…" in text


def test_long_normal_description_fits_untouched():
    desc = "а" * 500
    assert desc in card_caption("Аня", 20, "ИС-21", desc, footer="x")


def test_times_word():
    from app.bot.texts import times_word

    assert [times_word(n) for n in (1, 2, 4, 5, 11, 12, 14, 21, 22, 25, 100, 101, 111)] == [
        "раз", "раза", "раза", "раз", "раз", "раз", "раз", "раз", "раза", "раз", "раз", "раз", "раз",
    ]
