"""Обработка загруженных фото (раздел 8.1 ТЗ).

Чистые функции на Pillow, без обращения к Telegram и БД. Тяжёлую часть вызывают
через asyncio.to_thread, чтобы не блокировать приём апдейтов.

Результат: WebP до 1080 пикселей по длинной стороне, качество 75 (при размере больше
150 КБ снижаем шагами по 5 до 55), без EXIF и геоданных, плюс миниатюра 320 пикселей.
"""

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_INPUT_BYTES = 10 * 1024 * 1024
MAX_INPUT_PIXELS = 50_000_000  # защита от «бомб распаковки»
MAX_SIDE = 1080
THUMB_SIDE = 320
TARGET_BYTES = 150 * 1024
QUALITY_START, QUALITY_MIN, QUALITY_STEP = 75, 55, 5
THUMB_QUALITY = 70
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class ImageError(Exception):
    """Текст ошибки показывается пользователю как есть."""


@dataclass(frozen=True)
class ProcessedPhoto:
    main: bytes
    thumb: bytes
    width: int
    height: int
    sha256: str  # хэш исходных байтов
    phash: str  # dHash, 16 hex-символов


def _encode(img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality, method=4)
    return buf.getvalue()


def dhash(img: Image.Image) -> str:
    """Перцептивный хэш: одинаковые и почти одинаковые картинки дают близкие значения."""
    small = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = small.tobytes()  # режим L: ровно один байт на пиксель
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (1 if px[row * 9 + col] > px[row * 9 + col + 1] else 0)
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _to_rgb(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img.convert("RGB")


def process_image(data: bytes) -> ProcessedPhoto:
    if len(data) > MAX_INPUT_BYTES:
        raise ImageError("Фото слишком большое. Максимум 10 МБ.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()  # ловит битые файлы
        img = Image.open(io.BytesIO(data))  # после verify файл нужно открыть заново
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ImageError("Не удалось прочитать фото. Отправь обычное изображение.") from None

    if img.format not in ALLOWED_FORMATS:
        raise ImageError("Поддерживаются фото в форматах JPEG, PNG и WebP.")
    if img.width * img.height > MAX_INPUT_PIXELS:
        raise ImageError("У фото слишком большое разрешение.")

    try:
        img = ImageOps.exif_transpose(img)  # применяем поворот из EXIF
        img = _to_rgb(img)
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)  # только уменьшает
    except (OSError, ValueError):
        raise ImageError("Не удалось обработать фото. Попробуй другое.") from None

    # Метаданные (EXIF, геоданные) не переносим: save() без параметров exif их не пишет
    quality = QUALITY_START
    main = _encode(img, quality)
    while len(main) > TARGET_BYTES and quality > QUALITY_MIN:
        quality -= QUALITY_STEP
        main = _encode(img, quality)

    thumb_img = img.copy()
    thumb_img.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    thumb_img.save(buf, format="WEBP", quality=THUMB_QUALITY, method=4)

    return ProcessedPhoto(
        main=main,
        thumb=buf.getvalue(),
        width=img.width,
        height=img.height,
        sha256=hashlib.sha256(data).hexdigest(),
        phash=dhash(img),
    )


def webp_to_jpeg(data: bytes) -> bytes:
    """Для повторной загрузки в Telegram с диска (если file_id перестал работать)."""
    with Image.open(io.BytesIO(data)) as img:
        out = io.BytesIO()
        _to_rgb(img).save(out, format="JPEG", quality=88)
        return out.getvalue()
