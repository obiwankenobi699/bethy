"""Personal WhatsApp transport: reader for the owner's Go bridge.

The bridge itself is the Go program in services/whatsapp_bridge/
(built as bethy-whatsapp-bridge); this module is its reader/client —
it polls the bridge's SQLite database for new owner messages and
POSTs replies to its /api/send (N-07: two different programs used to
answer to "bridge"). Owner check, dedupe, dispatch and reply run in
the shared pipeline (bethy.transports.pipeline), the same code the
Cloud API transport runs.
"""

import asyncio
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx

from bethy.config import Settings, load_settings, load_sites
from bethy.store import Store
from bethy.transports.pipeline import MESSAGE_LIMIT, handle_incoming, send_with_retry

logger = logging.getLogger(__name__)


def read_messages(
    after_rowid: int, started_at: int, bridge_db: Path | None = None
) -> list[tuple[int, str, str, str, str]]:
    if bridge_db is None:
        bridge_db = load_settings().bridge_db
    uri = f"file:{bridge_db.resolve()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
        return db.execute(
            "SELECT rowid, id, chat_jid, sender, content FROM messages "
            "WHERE rowid > ? AND is_from_me = 0 "
            "AND CAST(strftime('%s', timestamp) AS INTEGER) >= ? "
            "ORDER BY rowid LIMIT 100",
            (after_rowid, started_at),
        ).fetchall()


_client: httpx.AsyncClient | None = None


def _shared_client() -> httpx.AsyncClient:
    """One HTTP client for all sends (B-33), created lazily on the
    bridge reader's event loop."""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=20)
    return _client


async def send(text: str, settings: Settings | None = None) -> None:
    settings = settings if settings is not None else load_settings()

    async def _post() -> httpx.Response:
        response = await _shared_client().post(
            settings.bridge_url.rstrip("/") + "/api/send",
            json={"recipient": settings.allowed_number, "message": text[:MESSAGE_LIMIT]},
        )
        response.raise_for_status()
        return response

    await send_with_retry(_post)


async def run_bridge() -> None:
    settings = load_settings()
    settings.require_bridge()
    store = Store(settings.data_dir)
    sites = load_sites(settings.sites_file)
    started_at = int(time.time())
    with closing(sqlite3.connect(f"file:{settings.bridge_db.resolve()}?mode=ro", uri=True)) as db:
        cursor = db.execute("SELECT coalesce(max(rowid), 0) FROM messages").fetchone()[0]
    logger.info("Listening for new owner messages after row %s", cursor)

    async def send_reply(reply: str) -> None:
        await send(reply, settings)

    while True:
        try:
            # The poll query is synchronous SQLite I/O; keep it off the
            # event loop (B-18). Rows are then processed strictly in
            # order, one at a time, as before — that sequential
            # guarantee is intentional (message ordering).
            rows = await asyncio.to_thread(
                read_messages, cursor, started_at, settings.bridge_db
            )
            for rowid, message_id, chat_jid, sender, text in rows:
                cursor = rowid
                if "@g.us" in chat_jid:
                    continue
                # Owner check, dedupe claim/finish, dispatch and reply
                # run in the shared pipeline — the same code the Cloud
                # API transport runs.
                number = sender.split("@")[0].split(":")[0]
                await handle_incoming(
                    store=store,
                    sites=sites,
                    message_id=message_id,
                    sender_number=number,
                    text=text,
                    allowed_number=settings.allowed_number,
                    send=send_reply,
                )
        except (OSError, sqlite3.Error, httpx.HTTPError):
            logger.exception("Bridge unavailable; retrying")
        await asyncio.sleep(1.5)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_bridge())


if __name__ == "__main__":
    main()
