"""Настройки из таблицы `settings` с кэшем в Redis на 60 секунд.

Сервис ничего не знает об aiogram, чтобы им мог пользоваться и воркер,
и будущая веб-панель (раздел 10.2 ТЗ).
"""

import json
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.defaults import SETTINGS, defaults
from app.models import ModerationAction, Setting

CACHE_KEY = "settings:all"
CACHE_TTL = 60


class SettingsService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], redis: Redis):
        self._sf = session_factory
        self._redis = redis

    async def ensure_defaults(self) -> None:
        """Заводит недостающие ключи значениями по умолчанию. Существующие не трогает."""
        async with self._sf() as session:
            rows = [{"key": key, "value": value} for key, value in defaults().items()]
            stmt = insert(Setting).values(rows).on_conflict_do_nothing(index_elements=["key"])
            await session.execute(stmt)
            await session.commit()

    async def get_all(self) -> dict[str, Any]:
        cached = await self._redis.get(CACHE_KEY)
        if cached:
            return json.loads(cached)
        async with self._sf() as session:
            result = await session.execute(select(Setting.key, Setting.value))
            stored = {key: value for key, value in result.all()}
        # Неизвестные ключи из БД отбрасываем, недостающие берём из значений по умолчанию
        merged = {**defaults(), **{k: v for k, v in stored.items() if k in SETTINGS}}
        await self._redis.set(CACHE_KEY, json.dumps(merged), ex=CACHE_TTL)
        return merged

    async def get(self, key: str) -> Any:
        return (await self.get_all())[key]

    async def set(self, key: str, raw_value: Any, actor_id: int) -> Any:
        """Меняет настройку: проверка диапазона, запись в БД и в журнал. Бросает ValueError."""
        spec = SETTINGS.get(key)
        if spec is None:
            raise ValueError(f"неизвестная настройка: {key}")
        value = spec.validate(raw_value)
        async with self._sf() as session:
            stmt = insert(Setting).values(key=key, value=value, updated_by=actor_id)
            stmt = stmt.on_conflict_do_update(
                index_elements=["key"], set_={"value": value, "updated_by": actor_id}
            )
            await session.execute(stmt)
            session.add(
                ModerationAction(
                    actor_id=actor_id, action="change_setting", comment=f"{key}={value}"
                )
            )
            await session.commit()
        await self._redis.delete(CACHE_KEY)
        return value
