"""The one owner-message pipeline shared by both WhatsApp transports.

Before this module, the Cloud API webhook (bethy/main.py) and the
personal bridge reader (bethy/bridge.py) each carried a copy-pasted
claim -> dispatch -> send -> finish sequence (S-04) — including the
same hard-coded error string — but with different claim ordering and
different failure labels, so a fix applied to one silently missed the
other. Both transports now adapt their arrivals to
:func:`handle_incoming` and supply only a ``send`` callable.

The pipeline owns, in order:

1. the owner check (the sender number must equal the allowed number),
2. the dedupe claim (a message id is processed at most once; see
   bethy.store.message_log for the claim lifecycle),
3. dispatch through bethy.agent.handle — the one dispatch path,
4. sending the reply, or the shared failure reply when dispatch or
   sending raises,
5. finishing the dedupe claim with the outcome.

The synchronous store calls run in a worker thread so they never
block the caller's event loop (B-18).
"""

import asyncio
import logging
from typing import Awaitable, Callable

import httpx

from bethy.agent import handle
from bethy.config import Site
from bethy.store import Store

logger = logging.getLogger(__name__)

#: WhatsApp replies are truncated to this many characters. Both
#: transports used to hard-code 4000 independently (B-33).
MESSAGE_LIMIT = 4000

#: The reply sent when a claimed message cannot be processed. It used
#: to be copy-pasted, identically, into both transports.
ERROR_REPLY = (
    "I could not complete that request. "
    "Check the server logs and site profile."
)

Send = Callable[[str], Awaitable[None]]


async def handle_incoming(
    *,
    store: Store,
    sites: dict[str, Site],
    message_id: str,
    sender_number: str,
    text: str,
    allowed_number: str,
    send: Send,
) -> str:
    """Process one incoming message end to end.

    ``sender_number`` must already be normalised to bare digits by the
    transport (no leading ``+``, no JID suffix). Returns the outcome:
    ``"skipped"`` (not the owner, or nothing to process), ``"duplicate"``
    (already claimed), ``"done"``, or ``"failed"``.
    """
    if sender_number != allowed_number or not message_id or not text:
        return "skipped"
    if not await asyncio.to_thread(store.claim_message, message_id):
        return "duplicate"
    status = "done"
    try:
        reply = await handle(text, sites, store)
        await send(reply)
    except Exception:
        status = "failed"
        logger.exception("Message processing failed for id %s", message_id)
        try:
            await send(ERROR_REPLY)
        except Exception:
            logger.exception(
                "Could not send error response for id %s", message_id
            )
    finally:
        await asyncio.to_thread(store.finish_message, message_id, status)
    return status


async def send_with_retry(
    send_once: Callable[[], Awaitable[httpx.Response]],
    *,
    attempts: int = 2,
    backoff_seconds: float = 0.5,
) -> httpx.Response:
    """Run one HTTP send, retrying a transient failure once (B-33).

    Transient means a transport error, a 429 (rate limit), or a 5xx.
    The response (or the raised error) of the final attempt is what
    the caller sees; non-transient HTTP errors are raised at once.
    """
    for attempt in range(attempts):
        try:
            return await send_once()
        except httpx.HTTPStatusError as error:
            transient = (
                error.response.status_code == 429
                or error.response.status_code >= 500
            )
            if not transient or attempt == attempts - 1:
                raise
        except httpx.TransportError:
            if attempt == attempts - 1:
                raise
        await asyncio.sleep(backoff_seconds * (attempt + 1))
    raise AssertionError("unreachable: attempts must be >= 1")
