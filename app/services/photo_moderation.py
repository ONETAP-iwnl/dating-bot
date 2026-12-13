"""Автомодерация фото через OpenAI omni-moderation-latest.

Любой флаг или недоступность API означает ручную проверку, а не автоматическое отклонение.
"""
import base64
import json
from dataclasses import dataclass

import aiohttp

from app.core.logging import get_logger

log = get_logger("photo_moderation")

CATEGORY_LABELS = {
    "sexual": "сексуальный контент",
    "sexual/minors": "сексуализация несовершеннолетних",
    "violence": "насилие",
    "violence/graphic": "жестокие сцены и кровь",
    "harassment": "травля",
    "harassment/threatening": "угрозы",
    "hate": "ненависть",
    "hate/threatening": "угрозы на почве ненависти",
    "illicit": "незаконный контент",
    "illicit/violent": "насильственный незаконный контент",
    "self-harm": "самоповреждение",
    "self-harm/intent": "намерение самоповреждения",
    "self-harm/instructions": "инструкции по самоповреждению",
}

@dataclass(frozen=True)
class PhotoModerationResult:
    manual_review: bool
    categories: tuple[str, ...]
    reason: str


async def moderate_photo(image: bytes, api_key: str, enabled: bool = True) -> PhotoModerationResult:
    if not enabled:
        return PhotoModerationResult(True, (), "Автомодерация отключена")
    if not api_key:
        return PhotoModerationResult(True, (), "Не настроен OPENAI_API_KEY")
    encoded = base64.b64encode(image).decode("ascii")
    payload = {
        "model": "omni-moderation-latest",
        "input": [{
            "type": "image_url",
            "image_url": {"url": f"data:image/webp;base64,{encoded}"}
        }]
    }
    timeout = aiohttp.ClientTimeout(total=25)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as http:
            async with http.post(
                "https://api.openai.com/v1/moderations",
                json=payload,
                headers={"Authorization": f"Bearer {api_key}"},
            ) as response:
                if response.status != 200:
                    body = (await response.text())[:300]
                    log.warning("openai_moderation_http_error", status=response.status, body=body)
                    return PhotoModerationResult(True, (), f"Ошибка API модерации: HTTP {response.status} {body}")
                data = await response.json()
        result = data["results"][0]
        categories = result.get("categories", {})
        detected = tuple(
            CATEGORY_LABELS.get(name, name)
            for name, value in categories.items()
            if value
        )
        if result.get("flagged") or detected:
            return PhotoModerationResult(True, detected, ", ".join(detected) or "Сработал флаг модерации")

        # Moderation endpoint не выделяет отдельно оружие, наркотики и мемы.
        # Для этих визуальных категорий используем отдельный vision-классификатор.
        vision_payload = {
            "model": "gpt-4o-mini",
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Ты классификатор изображений для дейтинг-бота. Не определяй личность, "
                        "возраст, национальность или другие личные признаки людей. "
                        "Верни только JSON: {\"non_person_image\": boolean, "
                        "\"weapon\": boolean, \"drugs\": boolean, "
                        "\"meme_or_screenshot\": boolean, \"uncertain\": boolean, "
                        "\"reason\": string}. Отмечай true только при визуально явном "
                        "наличии. При сомнении ставь uncertain=true. Обычная фотография "
                        "человека, включая пляжную одежду, не является нарушением сама по себе."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Классифицируй изображение для предварительной модерации."},
                        {"type": "image_url", "image_url": {"url": f"data:image/webp;base64,{encoded}"}},
                    ],
                },
            ],
        }
        async with aiohttp.ClientSession(timeout=timeout) as http:
            async with http.post(
                "https://api.openai.com/v1/chat/completions",
                json=vision_payload,
                headers={"Authorization": f"Bearer {api_key}"},
            ) as response:
                if response.status != 200:
                    body = (await response.text())[:300]
                    log.warning("openai_vision_http_error", status=response.status, body=body)
                    return PhotoModerationResult(
                        True, (), f"Ошибка визуальной классификации: HTTP {response.status} {body}"
                    )
                vision = await response.json()
        classification = json.loads(vision["choices"][0]["message"]["content"])
        flagged_labels = []
        if classification.get("non_person_image"):
            flagged_labels.append("не фотография человека")
        if classification.get("weapon"):
            flagged_labels.append("оружие")
        if classification.get("drugs"):
            flagged_labels.append("наркотики")
        if classification.get("meme_or_screenshot"):
            flagged_labels.append("мем или скриншот")
        if classification.get("uncertain"):
            flagged_labels.append("неоднозначное изображение")
        if flagged_labels:
            reason = ", ".join(flagged_labels)
            if classification.get("reason"):
                reason += f": {str(classification['reason'])[:180]}"
            return PhotoModerationResult(True, tuple(flagged_labels), reason)
        return PhotoModerationResult(False, (), "Фото прошло проверку контента и визуальную классификацию")
    except Exception as error:  # любая ошибка проверки ведёт к ручной модерации, не к падению бота
        log.warning("photo_moderation_failed", error=type(error).__name__, detail=str(error)[:200])
        return PhotoModerationResult(True, (), f"Ошибка проверки: {type(error).__name__} {str(error)[:120]}")
