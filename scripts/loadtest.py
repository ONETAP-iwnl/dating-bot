"""Нагрузочная проверка ленты и оценок на тестовых данных (раздел 11.3 ТЗ).

Создаёт N фиктивных пользователей с анкетами и историей оценок (Telegram ID от 9 000 000 000 000,
реальным людям они не мешают), затем замеряет время подбора анкеты и записи оценки при заданном
числе одновременных запросов. Цель из ТЗ: 10 000 пользователей, до 500 активных одновременно,
95-й перцентиль обработки на стороне бота не больше 300 мс.

Запуск (в контейнере бота, из папки /srv). Сначала остановите воркер, иначе он начнёт слать
уведомления несуществующим пользователям (Telegram ответит «chat not found»), и админы получат
оповещение о неудачных доставках:
    docker compose stop worker
    docker compose exec bot python scripts/loadtest.py --users 10000 --calls 500 --concurrency 20
    docker compose exec bot python scripts/loadtest.py --cleanup
    docker compose start worker

Не запускайте на боевой базе в рабочее время: скрипт создаёт десятки тысяч строк и нагружает базу.
"""

import argparse
import asyncio
from datetime import UTC, datetime
import random
import statistics
import time

from redis.asyncio import Redis
from sqlalchemy import delete, func, insert, select

from app.core.config import get_config
from app.core.db import make_engine, make_session_factory
from app.core.defaults import defaults
from app.models import Interaction, Outbox, Profile, User
from app.services import feed as feed_service
from app.services import profiles as profiles_service
from app.services import ratings as ratings_service

BASE = 9_000_000_000_000
GROUPS = [f"{prefix}-{number}" for prefix in ("ИС", "ПО", "ЭК", "ЮР", "МД", "ФК") for number in range(11, 15)]
TARGET_P95_MS = 300
INTERACTIONS_PER_USER = 30
CHUNK = 4000


def user_id(index: int) -> int:
    return BASE + index


async def seed(session_factory, users: int) -> None:
    async with session_factory() as session:
        existing = await session.scalar(select(func.count()).select_from(User).where(User.id >= BASE))
    if existing >= users:
        print(f"Тестовые данные уже есть: {existing} пользователей, пропускаю создание.")
        return
    await cleanup(session_factory, None, quiet=True)

    print(f"Создаю {users} пользователей...")
    rng = random.Random(42)
    genders = [rng.choice(("male", "female")) for _ in range(users)]
    async with session_factory() as session:
        for start in range(0, users, CHUNK):
            indexes = range(start, min(start + CHUNK, users))
            await session.execute(
                insert(User),
                [{"id": user_id(i), "username": f"load{i}"} for i in indexes],
            )
            profiles = []
            for i in indexes:
                opposite = "female" if genders[i] == "male" else "male"
                group = rng.choice(GROUPS)
                profiles.append(
                    {
                        "user_id": user_id(i),
                        "gender": genders[i],
                        "looking_for": opposite if rng.random() < 0.85 else "any",
                        "nickname": f"Тест{i}",
                        "age": rng.randint(18, 30),
                        "group_name": group,
                        "group_norm": group.lower(),
                        "description": "Нагрузочная проверка",
                        "status": "active",
                        "needs_review": False,
                        "approved_at": datetime.now(UTC),  # без одобрения оценивать нельзя
                    }
                )
            await session.execute(insert(Profile), profiles)
        await session.commit()

    print(f"Создаю историю оценок (~{users * INTERACTIONS_PER_USER} строк)...")
    async with session_factory() as session:
        rows: list[dict] = []
        for viewer in range(users):
            for target in rng.sample(range(users), min(users, INTERACTIONS_PER_USER + 1)):
                if target == viewer:
                    continue
                is_rate = rng.random() < 0.7
                rows.append(
                    {
                        "viewer_id": user_id(viewer),
                        "target_id": user_id(target),
                        "kind": "rate" if is_rate else "skip",
                        "score": rng.randint(1, 10) if is_rate else None,
                    }
                )
            if len(rows) >= CHUNK:
                await session.execute(insert(Interaction), rows)
                rows.clear()
        if rows:
            await session.execute(insert(Interaction), rows)
        await session.commit()


async def cleanup(session_factory, redis: Redis | None, quiet: bool = False) -> None:
    async with session_factory() as session:
        await session.execute(delete(Outbox).where(Outbox.user_id >= BASE))
        # Профили, оценки и матчи удаляются каскадом вместе с пользователями
        await session.execute(delete(User).where(User.id >= BASE))
        await session.commit()
    if redis is not None:
        for prefix in ("feed", "cur"):
            async for key in redis.scan_iter(f"{prefix}:{BASE}*"):
                await redis.delete(key)
    if not quiet:
        print("Тестовые данные удалены.")


async def timed(semaphore: asyncio.Semaphore, action) -> float:
    async with semaphore:
        started = time.perf_counter()
        await action()
        return (time.perf_counter() - started) * 1000


def report(title: str, samples: list[float], total_seconds: float) -> bool:
    samples = sorted(samples)
    p95 = samples[int(len(samples) * 0.95) - 1] if len(samples) >= 20 else samples[-1]
    p50 = statistics.median(samples)
    print(
        f"{title}: {len(samples)} вызовов за {total_seconds:.1f} с, "
        f"p50 {p50:.0f} мс, p95 {p95:.0f} мс, макс {samples[-1]:.0f} мс "
        f"({'в норме' if p95 <= TARGET_P95_MS else 'ВЫШЕ ЦЕЛИ ' + str(TARGET_P95_MS) + ' мс'})"
    )
    return p95 <= TARGET_P95_MS


async def run(users: int, calls: int, concurrency: int) -> bool:
    config = get_config()
    engine = make_engine(config.database_url)
    session_factory = make_session_factory(engine)
    redis = Redis.from_url(config.redis_url, decode_responses=True)
    settings = defaults()
    rng = random.Random()
    semaphore = asyncio.Semaphore(concurrency)

    try:
        print("Напоминание: воркер должен быть остановлен (docker compose stop worker).")
        await seed(session_factory, users)

        async def one_feed() -> None:
            viewer_id = user_id(rng.randrange(users))
            await redis.delete(feed_service.queue_key(viewer_id))  # холодный старт: худший случай
            async with session_factory() as session:
                viewer = await profiles_service.get_profile(session, viewer_id)
                await feed_service.next_target(session, redis, viewer, settings)

        async def one_rate() -> None:
            viewer_id, target_id = user_id(rng.randrange(users)), user_id(rng.randrange(users))
            async with session_factory() as session:
                await ratings_service.rate(session, viewer_id, target_id, rng.randint(1, 10), settings)

        print(f"Замеряю: {calls} вызовов, одновременно {concurrency}...")
        results = []
        for title, action in (("Подбор анкеты", one_feed), ("Оценка", one_rate)):
            started = time.perf_counter()
            samples = await asyncio.gather(*(timed(semaphore, action) for _ in range(calls)))
            results.append(report(title, list(samples), time.perf_counter() - started))
        return all(results)
    finally:
        # Уведомления, которые породили тестовые оценки, отправлять некому: убираем их из очереди
        async with session_factory() as session:
            await session.execute(delete(Outbox).where(Outbox.user_id >= BASE))
            await session.commit()
        await redis.aclose()
        await engine.dispose()


async def run_cleanup() -> None:
    config = get_config()
    engine = make_engine(config.database_url)
    redis = Redis.from_url(config.redis_url, decode_responses=True)
    try:
        await cleanup(make_session_factory(engine), redis)
    finally:
        await redis.aclose()
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--users", type=int, default=10_000, help="сколько тестовых пользователей")
    parser.add_argument("--calls", type=int, default=500, help="сколько вызовов замерять")
    parser.add_argument("--concurrency", type=int, default=20, help="сколько вызовов одновременно")
    parser.add_argument("--cleanup", action="store_true", help="только удалить тестовые данные")
    args = parser.parse_args()
    if args.cleanup:
        asyncio.run(run_cleanup())
        return
    ok = asyncio.run(run(args.users, args.calls, args.concurrency))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
