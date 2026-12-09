"""Порядок анкет в ленте (раздел 5.4 ТЗ). Чистая функция, без внешних зависимостей."""

WAITING_EVERY = 3  # каждая третья анкета в ленте — та, кто уже оценил зрителя


def interleave(base: list[int], waiting: list[int], every: int = WAITING_EVERY) -> list[int]:
    """Вставляет «ждущих ответа» в каждую `every`-ю позицию, остальные места занимает base.

    Дубликаты убираются (ждущий не повторяется в base). Когда ждущие кончились,
    места занимает base, а когда кончилась base, дальше идут оставшиеся ждущие.
    """
    waiting_queue = list(dict.fromkeys(waiting))
    waiting_set = set(waiting_queue)
    base_queue = [uid for uid in dict.fromkeys(base) if uid not in waiting_set]

    result: list[int] = []
    while waiting_queue or base_queue:
        take_waiting = (len(result) + 1) % every == 0
        if (take_waiting and waiting_queue) or not base_queue:
            result.append(waiting_queue.pop(0))
        else:
            result.append(base_queue.pop(0))
    return result
