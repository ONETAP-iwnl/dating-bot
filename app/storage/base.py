from abc import ABC, abstractmethod


class PhotoStorage(ABC):
    """Интерфейс хранилища фото (раздел 8.2 ТЗ).

    Бизнес-логика работает только с ним. В MVP — LocalDisk, позже можно
    подключить S3-совместимое хранилище без правок сервисов.
    Ключ — относительный путь вида `ab/cd/<uuid>.webp`, он же пишется в БД.
    """

    @abstractmethod
    async def save(self, key: str, data: bytes) -> None: ...

    @abstractmethod
    async def read(self, key: str) -> bytes: ...

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Удаляет файл. Отсутствие файла не считается ошибкой."""

    @abstractmethod
    async def exists(self, key: str) -> bool: ...
