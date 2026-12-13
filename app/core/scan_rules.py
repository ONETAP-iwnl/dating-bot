"""Правила решения по результату OCR и поиска QR. Без зависимостей, чтобы проверяться тестами."""

from app.core.ad_filter import find_ads

MIN_WORD_CONF = 70  # уверенность Tesseract в слове, %
MIN_WORD_LEN = 3
MANY_WORDS = 5  # столько уверенно распознанных слов считаем «много текста»


def confident_words(data: dict[str, list]) -> list[str]:
    """Слова из ответа image_to_data, в которых Tesseract уверен. Шум на фото отсекается."""
    words = []
    for text, conf in zip(data.get("text", []), data.get("conf", []), strict=False):
        word = str(text).strip()
        try:
            confidence = float(conf)
        except (TypeError, ValueError):
            continue
        if confidence >= MIN_WORD_CONF and len(word) >= MIN_WORD_LEN and any(c.isalpha() for c in word):
            words.append(word)
    return words


def decide(qr_found: bool, words: list[str]) -> tuple[str, ...]:
    reasons: list[str] = []
    if qr_found:
        reasons.append("QR-код на фото")
    if words:
        ads = find_ads(" ".join(words))
        if ads:
            reasons.append("реклама в тексте на фото: " + ", ".join(ads))
        elif len(words) >= MANY_WORDS:
            reasons.append("много текста на фото (скриншот, мем или баннер)")
    return tuple(reasons)
