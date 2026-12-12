from functools import lru_cache
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Config(BaseSettings):
    """Конфигурация из переменных окружения (см. .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: str
    # NoDecode: отключает попытку прочитать значение как JSON, разбираем сами (1,2,3)
    admin_ids: Annotated[list[int], NoDecode] = []

    webhook_url: str = ""
    webhook_secret: str = ""
    app_port: int = 8080

    database_url: str
    redis_url: str = "redis://localhost:6379/0"

    photo_dir: str = "/data/photos"
    openai_api_key: str = ""
    photo_moderation_enabled: bool = True
    log_level: str = "INFO"

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_admin_ids(cls, value):
        # ADMIN_IDS=1,2,3 -> [1, 2, 3]; пустая строка -> []
        if isinstance(value, str):
            return [int(part) for part in value.split(",") if part.strip()]
        return value

    @property
    def use_webhook(self) -> bool:
        return bool(self.webhook_url)


@lru_cache
def get_config() -> Config:
    return Config()
