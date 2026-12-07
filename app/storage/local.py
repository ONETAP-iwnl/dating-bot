import asyncio
import os
import uuid
from pathlib import Path

from app.storage.base import PhotoStorage


def make_key(file_id: uuid.UUID, suffix: str = "") -> str:
    """Ключ с шардированием по первым байтам UUID, чтобы каталог не распухал.

    Пример: `3f/a1/3fa1c2...e9.webp` или `3f/a1/3fa1c2...e9_thumb.webp`.
    """
    hex_id = file_id.hex
    return f"{hex_id[:2]}/{hex_id[2:4]}/{hex_id}{suffix}.webp"


class LocalDisk(PhotoStorage):
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        # Защита от выхода за пределы каталога через `..` или абсолютные пути
        if self.root != path and self.root not in path.parents:
            raise ValueError(f"недопустимый ключ: {key!r}")
        return path

    async def save(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(self._save_sync, key, data)

    def _save_sync(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Пишем во временный файл и переименовываем: недописанных файлов не бывает
        tmp = path.with_name(path.name + f".{uuid.uuid4().hex}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)

    async def read(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, True)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)
