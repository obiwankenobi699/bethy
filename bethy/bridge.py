"""Personal WhatsApp transport using the owner's Go bridge directly, without MCP."""

import asyncio
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx

from bethy.agent import handle
from bethy.config import Settings, load_settings, load_sites
from bethy.db import Store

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


async def send(text: str, settings: Settings | None = None) -> None:
    settings = settings if settings is not None else load_settings()
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            settings.bridge_url.rstrip("/") + "/api/send",
            json={"recipient": settings.allowed_number, "message": text[:4000]},
        )
        response.raise_for_status()


async def run_bridge() -> None:
    settings = load_settings()
    settings.require_bridge()
    store = Store(settings.data_dir)
    sites = load_sites(settings.sites_file)
    started_at = int(time.time())
    with closing(sqlite3.connect(f"file:{settings.bridge_db.resolve()}?mode=ro", uri=True)) as db:
        cursor = db.execute("SELECT coalesce(max(rowid), 0) FROM messages").fetchone()[0]
    logger.info("Listening for new owner messages after row %s", cursor)
    while True:
        try:
            rows = read_messages(cursor, started_at, settings.bridge_db)
            for rowid, message_id, chat_jid, sender, text in rows:
                cursor = rowid
                number = sender.split("@")[0].split(":")[0]
                if (number != settings.allowed_number or "@g.us" in chat_jid
                        or not message_id or not text or not store.claim_message(message_id)):
                    continue
                status = "done"
                try:
                    await send(await handle(text, sites, store), settings)
                except Exception:
                    status = "failed"
                    logger.exception("Message processing failed for id %s", message_id)
                    try:
                        await send("I could not complete that request. Check the server logs and site profile.", settings)
                    except Exception:
                        logger.exception("Could not send error response")
                finally:
                    store.finish_message(message_id, status)
        except (OSError, sqlite3.Error, httpx.HTTPError):
            logger.exception("Bridge unavailable; retrying")
        await asyncio.sleep(1.5)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_bridge())


if __name__ == "__main__":
    main()
