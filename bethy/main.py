"""Webhook server for owner-only WhatsApp requests."""

import logging

import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from bethy.agent import handle
from bethy.config import Settings, load_settings, load_sites
from bethy.db import Store
from bethy.whatsapp import incoming_texts, send_text, valid_signature

logger = logging.getLogger(__name__)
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


async def process(message_id: str, text: str) -> None:
    settings = current_settings()
    status = "done"
    try:
        reply = await handle(text, app.state.sites, app.state.store)
        await send_text(settings, reply)
    except Exception:
        status = "failed"
        logger.exception("Message processing failed for id %s", message_id)
        try:
            await send_text(settings, "I could not complete that request. Check the server logs and site profile.")
        except Exception:
            logger.exception("Could not send error response for id %s", message_id)
    finally:
        app.state.store.finish_message(message_id, status)


@app.post("/webhook")
async def receive_webhook(request: Request, background: BackgroundTasks) -> dict:
    settings = current_settings()
    body = await request.body()
    if not valid_signature(body, request.headers.get("X-Hub-Signature-256", ""), settings.app_secret):
        raise HTTPException(status_code=403)
    payload = await request.json()
    for message_id, sender, text in incoming_texts(payload):
        if sender.lstrip("+") != settings.allowed_number or not message_id or not text:
            continue
        if app.state.store.claim_message(message_id):
            background.add_task(process, message_id, text)
    return {"received": True}


def run() -> None:
    uvicorn.run("bethy.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    run()
