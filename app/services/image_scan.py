"""Бесплатная проверка фото на рекламу: QR-коды и текст на картинке.

Работает локально (OpenCV и Tesseract), фото никуда не отправляются. Если библиотеки или
Tesseract недоступны, проверка пропускается, а не отправляет все фото модератору.
Функция синхронная и тяжёлая: вызывать через asyncio.to_thread.
"""

import io
from dataclasses import dataclass

from app.core.logging import get_logger
from app.core.scan_rules import confident_words, decide

log = get_logger("image_scan")

OCR_TIMEOUT = 10  # секунд на фото


@dataclass(frozen=True)
class ScanResult:
    reasons: tuple[str, ...]
    available: bool = True


def scan_image(image: bytes) -> ScanResult:
    try:
        import cv2
        import numpy as np
        import pytesseract
        from PIL import Image
    except ImportError as error:
        log.warning("image_scan_unavailable", error=str(error))
        return ScanResult((), available=False)

    try:
        rgb = Image.open(io.BytesIO(image)).convert("RGB")
        gray = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2GRAY)

        decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(gray)
        qr_found = bool(decoded)

        data = pytesseract.image_to_data(
            gray,
            lang="rus+eng",
            config="--psm 11",
            output_type=pytesseract.Output.DICT,
            timeout=OCR_TIMEOUT,
        )
        return ScanResult(decide(qr_found, confident_words(data)))
    except Exception as error:  # нет tesseract, тайм-аут OCR, битая картинка
        log.warning("image_scan_failed", error=type(error).__name__, detail=str(error)[:200])
        return ScanResult((), available=False)
