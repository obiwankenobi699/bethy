"""Official WhatsApp Cloud API transport."""

import hashlib
import hmac

import httpx

from bethy.config import Settings


def valid_signature(body: bytes, signature: str, app_secret: str) -> bool:
    expected = "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def incoming_texts(payload: dict):
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for message in change.get("value", {}).get("messages", []):
                if message.get("type") == "text":
                    yield message.get("id"), message.get("from", ""), message.get("text", {}).get("body", "")


async def send_text(settings: Settings, body: str) -> None:
    url = (f"https://graph.facebook.com/{settings.api_version}/"
           f"{settings.phone_number_id}/messages")
    data = {
        "messaging_product": "whatsapp",
        "to": settings.allowed_number,
        "type": "text",
        "text": {"body": body[:4000]},
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            url, json=data, headers={"Authorization": f"Bearer {settings.access_token}"}
        )
        response.raise_for_status()
