"""Текст карточки анкеты. Без зависимостей от aiogram, чтобы проверять тестами."""

import html

CAPTION_LIMIT = 1000  # у Telegram предел 1024 символа на подпись к фото


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def clip_escaped(text: str, limit: int) -> str:
    """Обрезает текст так, чтобы после экранирования он занимал не больше limit символов."""
    if len(esc(text)) <= limit:
        return esc(text)
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if len(esc(text[:mid].rstrip())) + 1 <= limit:
            low = mid
        else:
            high = mid - 1
    return esc(text[:low].rstrip()) + "…"


def card_caption(
    nickname: str, age: int, group: str, description: str | None, footer: str | None = None
) -> str:
    """Подпись карточки (HTML). Экранирование может раздуть текст (& превращается в &amp;),
    поэтому при превышении лимита Telegram описание аккуратно укорачивается."""

    def build(desc: str | None) -> str:
        lines = [f"✨ <b>{esc(nickname)}</b>, {age}", f"🎓 <i>{esc(group)}</i>"]
        if desc:
            lines += ["", f"💭 <i>{esc(desc)}</i>"]
        if footer:
            lines += ["", footer]
        return "\n".join(lines)

    text = build(description)
    if len(text) <= CAPTION_LIMIT or not description:
        return text

    # Ищем самый длинный префикс описания, при котором подпись помещается в лимит
    low, high = 0, len(description)
    while low < high:
        mid = (low + high + 1) // 2
        if len(build(description[:mid].rstrip() + "…")) <= CAPTION_LIMIT:
            low = mid
        else:
            high = mid - 1
    cut = description[:low].rstrip()
    return build(f"{cut}…" if cut else None)
