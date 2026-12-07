import uuid

import pytest

from app.storage.local import LocalDisk, make_key


def test_make_key_is_sharded():
    file_id = uuid.UUID("3fa1c2d4-e5f6-4789-abcd-ef0123456789")
    assert make_key(file_id) == "3f/a1/3fa1c2d4e5f64789abcdef0123456789.webp"
    assert make_key(file_id, "_thumb").endswith("_thumb.webp")


async def test_save_read_delete(tmp_path):
    storage = LocalDisk(tmp_path)
    key = make_key(uuid.uuid4())
    assert not await storage.exists(key)

    await storage.save(key, b"data")
    assert await storage.exists(key)
    assert await storage.read(key) == b"data"
    # Временных файлов после записи не остаётся
    assert not list(tmp_path.rglob("*.tmp"))

    await storage.delete(key)
    assert not await storage.exists(key)


async def test_delete_missing_file_is_not_an_error(tmp_path):
    await LocalDisk(tmp_path).delete("aa/bb/missing.webp")


async def test_overwrite_replaces_content(tmp_path):
    storage = LocalDisk(tmp_path)
    await storage.save("aa/bb/x.webp", b"one")
    await storage.save("aa/bb/x.webp", b"two")
    assert await storage.read("aa/bb/x.webp") == b"two"


@pytest.mark.parametrize("key", ["../outside.webp", "/etc/passwd", "aa/../../outside.webp"])
async def test_path_traversal_is_rejected(tmp_path, key):
    storage = LocalDisk(tmp_path)
    with pytest.raises(ValueError):
        await storage.save(key, b"x")
