"""Meta WhatsApp Cloud API transport: webhook server + API sender.

This is one transport, so it lives in one module (it used to be split
across bethy/main.py — the FastAPI webhook — and bethy/whatsapp.py —
signature, payload parsing and sending). Owner check, dedupe,
dispatch and reply run in the shared pipeline
(bethy.transports.pipeline), the same code the bridge transport runs.
"""

import hashlib
import hmac
import logging

import httpx
import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from bethy.config import Settings, load_settings, load_sites
from bethy.store import Store
from bethy.transports.pipeline import MESSAGE_LIMIT, handle_incoming, send_with_retry

logger = logging.getLogger(__name__)


# -- Meta API primitives -------------------------------------------------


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


# -- Webhook application ---------------------------------------------------

app = FastAPI(title="BETHY")


def current_settings() -> Settings:
    """The app's settings, loaded explicitly at startup.

    Falls back to loading them on first use so a handler never reads
    an import-time global (B-11).
    """
    settings = getattr(app.state, "settings", None)
    if settings is None:
        settings = load_settings()
        app.state.settings = settings
    return settings


@app.on_event("startup")
def startup() -> None:
    settings = load_settings()
    settings.require_whatsapp()
    app.state.settings = settings
    app.state.store = Store(settings.data_dir)
    app.state.sites = load_sites(settings.sites_file)


@app.get("/webhook")
def verify_webhook(
    mode: str = Query(alias="hub.mode"),
    token: str = Query(alias="hub.verify_token"),
    challenge: str = Query(alias="hub.challenge"),
) -> PlainTextResponse:
    if mode != "subscribe" or token != current_settings().verify_token:
        raise HTTPException(status_code=403)
    return PlainTextResponse(challenge)


async def process(message_id: str, sender: str, text: str) -> None:
    """Run one webhook message through the shared pipeline."""
    settings = current_settings()

    async def send(reply: str) -> None:
        await send_text(settings, reply)

    await handle_incoming(
        store=app.state.store,
        sites=app.state.sites,
        message_id=message_id,
        sender_number=sender.lstrip("+"),
        text=text,
        allowed_number=settings.allowed_number,
        send=send,
    )


@app.post("/webhook")
async def receive_webhook(request: Request, background: BackgroundTasks) -> dict:
    settings = current_settings()
    body = await request.body()
    if not valid_signature(body, request.headers.get("X-Hub-Signature-256", ""), settings.app_secret):
        raise HTTPException(status_code=403)
    payload = await request.json()
    # Owner check, dedupe claim/finish, dispatch and reply all happen
    # in the shared pipeline, in the background task — the same code
    # the bridge transport runs.
    for message_id, sender, text in incoming_texts(payload):
        background.add_task(process, message_id, sender, text)
    return {"received": True}


def run() -> None:
    uvicorn.run("bethy.transports.cloud_api:app", host="127.0.0.1", port=8000)


def main() -> None:
    run()


if __name__ == "__main__":
    main()
