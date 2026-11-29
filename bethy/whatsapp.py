"""Official WhatsApp Cloud API transport."""

import hashlib
import hmac

import httpx

from bethy.config import Settings
from bethy.transports.pipeline import MESSAGE_LIMIT, send_with_retry


def valid_signature(body: bytes, signature: str, app_secret: str) -> bool:
    expected = "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def incoming_texts(payload: dict):
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for message in change.get("value", {}).get("messages", []):
                if message.get("type") == "text":
                    yield message.get("id"), message.get("from", ""), message.get("text", {}).get("body", "")


_client: httpx.AsyncClient | None = None


def _shared_client() -> httpx.AsyncClient:
    """One HTTP client for all sends, instead of a fresh TLS handshake
    per reply (B-33). Created lazily on the transport's event loop."""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=20)
    return _client


async def send_text(settings: Settings, body: str) -> None:
    url = (f"https://graph.facebook.com/{settings.api_version}/"
           f"{settings.phone_number_id}/messages")
    data = {
        "messaging_product": "whatsapp",
        "to": settings.allowed_number,
        "type": "text",
        "text": {"body": body[:MESSAGE_LIMIT]},
    }

    async def _post() -> httpx.Response:
        response = await _shared_client().post(
            url, json=data, headers={"Authorization": f"Bearer {settings.access_token}"}
        )
        response.raise_for_status()
        return response

    await send_with_retry(_post)
