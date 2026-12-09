import io
import random

import pytest
from PIL import Image, ImageDraw

from app.services.imaging import (
    MAX_SIDE,
    TARGET_BYTES,
    THUMB_SIDE,
    ImageError,
    dhash,
    hamming,
    process_image,
    webp_to_jpeg,
)


def make_image(size=(2000, 1500), mode="RGB", fmt="JPEG", **save_kwargs) -> bytes:
    """Картинка с градиентом и фигурами: реалистично сжимается."""
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    for x in range(0, size[0], 4):
        draw.line([(x, 0), (x, size[1])], fill=(x * 255 // size[0], 120, 255 - x * 255 // size[0]))
    draw.ellipse([size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4], fill=(240, 200, 20))
    img = img.convert(mode)
    buf = io.BytesIO()
    img.save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()


def open_webp(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    assert img.format == "WEBP"
    return img


def test_large_photo_is_downscaled_to_webp():
    result = process_image(make_image((4000, 3000)))
    main = open_webp(result.main)
    assert max(main.size) == MAX_SIDE
    assert (result.width, result.height) == main.size
    assert main.size[0] / main.size[1] == pytest.approx(4 / 3, abs=0.01)  # пропорции сохранены


def test_small_photo_is_never_upscaled():
    result = process_image(make_image((400, 300)))
    assert open_webp(result.main).size == (400, 300)


def test_main_fits_size_target_and_thumb_is_small():
    result = process_image(make_image())
    assert len(result.main) <= TARGET_BYTES
    assert max(open_webp(result.thumb).size) <= THUMB_SIDE
    assert len(result.thumb) < len(result.main)


def test_metadata_is_stripped():
    img = Image.new("RGB", (800, 600), (30, 90, 200))
    exif = img.getexif()
    exif[0x010F] = "SecretCamera"  # Make
    exif[0x8825] = {1: "N", 2: (55.0, 30.0, 0.0)}  # GPS
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    assert b"SecretCamera" in buf.getvalue()  # в исходнике метаданные есть

    result = process_image(buf.getvalue())
    assert b"SecretCamera" not in result.main
    assert len(open_webp(result.main).getexif()) == 0


def test_exif_rotation_is_applied():
    img = Image.new("RGB", (800, 400), (200, 50, 50))
    exif = img.getexif()
    exif[0x0112] = 6  # повернуть на 90 градусов
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    assert open_webp(process_image(buf.getvalue()).main).size == (400, 800)


def test_transparent_png_gets_white_background():
    img = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    out = open_webp(process_image(buf.getvalue()).main).convert("RGB")
    assert all(channel > 240 for channel in out.getpixel((100, 100)))


@pytest.mark.parametrize("payload", [b"", b"not an image", b"\xff\xd8\xff" + b"\x00" * 50])
def test_garbage_is_rejected(payload):
    with pytest.raises(ImageError):
        process_image(payload)


def test_truncated_file_is_rejected():
    data = make_image((800, 600))
    with pytest.raises(ImageError):
        process_image(data[: len(data) // 2])


def test_unsupported_format_is_rejected():
    buf = io.BytesIO()
    Image.new("RGB", (50, 50)).save(buf, format="GIF")
    with pytest.raises(ImageError):
        process_image(buf.getvalue())


def test_oversized_input_is_rejected():
    with pytest.raises(ImageError):
        process_image(b"\x00" * (10 * 1024 * 1024 + 1))


def test_same_input_gives_same_hashes_and_different_input_differs():
    first = process_image(make_image())
    again = process_image(make_image())
    assert first.sha256 == again.sha256
    assert first.phash == again.phash and len(first.phash) == 16

    other = Image.new("RGB", (600, 600))
    rnd = random.Random(7)
    pixels = [(rnd.randrange(256),) * 3 for _ in range(600 * 600)]
    other.putdata(pixels)
    buf = io.BytesIO()
    other.save(buf, format="PNG")
    different = process_image(buf.getvalue())
    assert different.sha256 != first.sha256
    assert hamming(first.phash, different.phash) > 3


def test_recompressed_copy_counts_as_near_duplicate():
    original = make_image((1200, 900), quality=92)
    resaved = make_image((1200, 900), quality=60)
    a, b = process_image(original), process_image(resaved)
    assert a.sha256 != b.sha256  # байты разные, а картинка та же
    assert hamming(a.phash, b.phash) <= 3


def test_dhash_and_hamming_basics():
    img = Image.new("RGB", (64, 64), (10, 10, 10))
    assert hamming(dhash(img), dhash(img)) == 0
    assert hamming("0000000000000000", "ffffffffffffffff") == 64


def test_webp_to_jpeg_roundtrip():
    webp = process_image(make_image((500, 400))).main
    jpeg = webp_to_jpeg(webp)
    img = Image.open(io.BytesIO(jpeg))
    assert img.format == "JPEG" and img.size == (500, 400)
