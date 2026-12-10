"""Текст статистики для админ-панели. Без зависимостей, чтобы проверять тестами."""

from html import escape
from typing import Any

PERIOD_TITLES = {"d": "сутки", "w": "7 дней", "m": "30 дней", "a": "всё время"}
GENDER_TITLES = {"male": "парни", "female": "девушки"}
STATUS_TITLES = {
    "new": "новые",
    "in_progress": "в работе",
    "resolved_banned": "в бан",
    "dismissed": "отклонены",
}


def pct(part: int | float | None, whole: int | float | None) -> str:
    if not whole:
        return "—"
    return f"{round(100 * (part or 0) / whole)}%"


def human_bytes(size: int | None) -> str:
    value = float(size or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            return f"{value:.0f} {unit}" if unit == "Б" else f"{value:.1f} {unit}"
        value /= 1024
    return "—"


def human_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} с"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} мин"
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} ч {minutes} мин"
    return f"{hours // 24} дн {hours % 24} ч"


def format_stats(data: dict[str, Any]) -> str:
    u, r, m, i = data["users"], data["ratings"], data["moderation"], data["infra"]
    title = PERIOD_TITLES.get(data["period"], data["period"])
    lines = [f"<b>📊 Статистика: {title}</b>", ""]

    lines += [
        "<b>Пользователи</b>",
        f"Всего: {u['total']} · новых за период: {u['new']}",
        f"Активные: сутки {u['dau']} · неделя {u['wau']} · месяц {u['mau']}",
        f"С анкетой: {u['with_profile']} · на паузе: {u['paused']} · заблокировали бота: {u['blocked_bot']}",
    ]
    genders = ", ".join(f"{GENDER_TITLES.get(k, k)} {v}" for k, v in sorted(u["genders"].items()))
    lines.append(f"Пол: {genders or '—'}")
    lines.append("Возраст: " + ", ".join(f"{k} — {v}" for k, v in u["ages"].items()))
    if u["top_groups"]:
        lines.append("Топ групп: " + ", ".join(f"{escape(n)} ({c})" for n, c in u["top_groups"]))

    average = f"{r['average']:.2f}" if r["average"] is not None else "—"
    distribution = " ".join(f"{score}:{r['distribution'].get(str(score), 0)}" for score in range(1, 11))
    lines += [
        "",
        "<b>Оценки</b>",
        f"Оценок: {r['rates']} · пропусков: {r['skips']} · средний балл: {average}",
        f"По баллам: {distribution}",
        f"Матчей: {r['matches']} ({pct(r['matches'], r['rates'])} от оценок)",
        f"Входящих оценок с ответом: {pct(r['answered'], r['real_total'])}",
    ]

    statuses = m["by_status"]
    decided_total = statuses.get("resolved_banned", 0) + statuses.get("dismissed", 0)
    status_line = ", ".join(f"{STATUS_TITLES[k]} {statuses.get(k, 0)}" for k in STATUS_TITLES)
    lines += [
        "",
        "<b>Модерация</b>",
        f"Жалобы: {status_line}",
        f"Решений «в бан»: {pct(statuses.get('resolved_banned', 0), decided_total)}, "
        f"«ничего не делать»: {pct(statuses.get('dismissed', 0), decided_total)}",
        f"Среднее время до решения: {human_duration(m['avg_seconds'])}",
        f"Анкет в теневом бане: {m['banned_total']}",
    ]
    for user_id, username, count, avg in m["moderators"]:
        name = f"@{escape(username)}" if username else str(user_id)
        lines.append(f"• {name}: {count} решений, в среднем {human_duration(avg)}")

    lines += [
        "",
        "<b>Инфраструктура</b>",
        f"Фото: {i['photos']} · каталог: {human_bytes(i['photo_bytes'])} · база: {human_bytes(i['db_bytes'])}",
        f"Ошибок доставки за сутки: {i['delivery_errors_24h']}",
        "",
        f"Обновлено: {data['built_at'].replace('T', ' ')} UTC (кэш 5 минут)",
    ]
    return "\n".join(lines)
