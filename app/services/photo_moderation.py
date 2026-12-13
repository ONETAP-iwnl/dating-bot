"""Автомодерация фото через OpenAI omni-moderation-latest (эндпоинт бесплатный).

Проверяет только категории этого эндпоинта: сексуальный контент, насилие, ненависть, незаконное,
самоповреждение. Рекламу, продажи и мемы он не определяет. Любой флаг или недоступность API
означает ручную проверку, а не автоматическое отклонение.
"""
import base64

from app.core.logging import get_logger
from app.core.photo_check import PhotoModerationResult, parse_moderation

log = get_logger("photo_moderation")


async def moderate_photo(image: bytes, api_key: str, enabled: bool = True) -> PhotoModerationResult:
    if not enabled:
        return PhotoModerationResult(True, (), "Автомодерация отключена")
    if not api_key:
        return PhotoModerationResult(True, (), "Не настроен OPENAI_API_KEY")
    import aiohttp  # здесь, чтобы разбор ответа проверялся тестами без aiohttp

    encoded = base64.b64encode(image).decode("ascii")
    payload = {
        "model": "omni-moderation-latest",
        "input": [{"type": "image_url", "image_url": {"url": f"data:image/webp;base64,{encoded}"}}],
    }
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as http:
            async with http.post(
                "https://api.openai.com/v1/moderations",
                json=payload,
                headers={"Authorization": f"Bearer {api_key}"},
            ) as response:
                if response.status != 200:
                    body = (await response.text())[:300]
                    log.warning("openai_moderation_http_error", status=response.status, body=body)
                    return PhotoModerationResult(
                        True, (), f"Ошибка API модерации: HTTP {response.status} {body}"
                    )
                data = await response.json()
        return parse_moderation(data)
    except Exception as error:  # любая ошибка проверки ведёт к ручной модерации, не к падению бота
        log.warning("photo_moderation_failed", error=type(error).__name__, detail=str(error)[:200])
        return PhotoModerationResult(True, (), f"Ошибка проверки: {type(error).__name__} {str(error)[:120]}")
