"""Бесплатная проверка текста на рекламу и продажи (без ИИ и без зависимостей).

Правила грубые: слово «продам» в шутке тоже сработает. Поэтому срабатывание означает
ручную проверку модератором, а не автоматический отказ. Сюда же идёт текст, распознанный на фото.
"""

import re

# Латинские буквы, похожие на русские: «рrодам» и «prodam» не должны обходить правила
_LOOKALIKE = str.maketrans("acekmhopxtyb", "асекмнорхтув")
_ZERO_WIDTH = re.compile("[​-‏⁠﻿­]")

# Основы слов: ловят все формы («продаю», «продаётся»), без \b в конце
AD_WORDS = (
    r"продам", r"продаю", r"продаем", r"продается", r"продажа", r"куплю", r"купить",
    r"скидк", r"акци[яи]", r"распродаж", r"заказ", r"доставк", r"прайс", r"цена",
    r"цены", r"оптом", r"розниц", r"магазин", r"каталог", r"услуг", r"реклам",
    r"подписывайся", r"подпишись", r"подписка", r"переходи", r"мой канал",
    r"крипт", r"биткоин", r"инвестиц", r"заработ", r"пассивный доход", r"ставки на",
    r"казино", r"букмекер", r"форекс", r"арбитраж", r"млм", r"сетевой маркетинг",
    r"набираю в команду", r"работа на дому", r"промокод", r"розыгрыш", r"бесплатно",
    r"интим", r"эскорт", r"массаж",
)
_AD_RE = re.compile("|".join(AD_WORDS))

# Соцсети и мессенджеры: контакты нужно оставлять через бота, а не в описании
_SOCIAL_RE = re.compile(
    r"\b(?:инст\w*|insta\w*|тикток|tiktok|ватсап\w*|вацап\w*|whatsapp|viber|вайбер"
    r"|телеграм\w*|telegram|snapchat|скайп|тг|tg|вк|vk|лс|личк\w*)\b"
)
_PRICE_RE = re.compile(r"\d\s*(?:₽|руб|р\.|€|\$|usd|usdt|евро|тенге|грн)|(?:₽|\$|€)\s*\d")
_SPACED_DIGITS = re.compile(r"(?<=\d)[\s\-().]+(?=\d)")
_PHONE_RE = re.compile(r"\d{10,}")


def _join_spaced_letters(text: str) -> str:
    """«п р о д а м» превращает в «продам»: подряд идущие одиночные буквы склеивает."""
    result: list[str] = []
    run: list[str] = []
    for token in text.split():
        if len(token) == 1 and token.isalpha():
            run.append(token)
            continue
        if len(run) >= 3:
            result.append("".join(run))
        else:
            result.extend(run)
        run = []
        result.append(token)
    result.append("".join(run)) if len(run) >= 3 else result.extend(run)
    return " ".join(result)


def normalize(text: str) -> str:
    value = _ZERO_WIDTH.sub("", text).lower().replace("ё", "е")
    return _join_spaced_letters(value)


def find_ads(*texts: str | None) -> list[str]:
    """Причины, по которым текст похож на рекламу. Пустой список, если всё чисто."""
    reasons: list[str] = []
    for raw in texts:
        if not raw:
            continue
        value = normalize(raw)
        variants = (value, value.translate(_LOOKALIKE))
        if any(_AD_RE.search(v) for v in variants):
            match = next(m.group(0) for v in variants if (m := _AD_RE.search(v)))
            reasons.append(f"рекламное слово «{match}»")
        if any(_SOCIAL_RE.search(v) for v in variants):
            reasons.append("соцсети или мессенджеры")
        if _PRICE_RE.search(value):
            reasons.append("цена")
        if _PHONE_RE.search(_SPACED_DIGITS.sub("", value)):
            reasons.append("номер телефона")
    return list(dict.fromkeys(reasons))
