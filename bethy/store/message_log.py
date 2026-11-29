"""Message deduplication log: which message IDs have been claimed.

A message is claimed before it is processed so a redelivery of the
same ID is ignored; the lifecycle in claim_message() makes sure a
claim left behind by a crashed process becomes retryable instead of
silently swallowing the message forever (B-02).
"""

import time

from bethy.store.database import Database

#: A message claimed as 'processing' for longer than this is assumed to
#: belong to a process that crashed or was restarted before it could call
#: finish_message(), and may be claimed again (B-02).
MESSAGE_CLAIM_STALE_SECONDS = 10 * 60


class MessageLog:
    def __init__(self, database: Database):
        self._database = database

    def claim_message(self, message_id: str, *, now: float | None = None) -> bool:
        """Claim a message for processing; True only for the claiming caller.

        A fresh insert claims the message. An existing row is reclaimable
        when its previous attempt finished as 'failed', or when it has been
        stuck in 'processing' for longer than MESSAGE_CLAIM_STALE_SECONDS
        (the claiming process crashed before finishing it, B-02). Rows with
        no claimed_at (written before that column existed) count as stale.
        A 'done' row is never reclaimable.
        """
        claimed_at = time.time() if now is None else now
        with self._database.connect() as db:
            cursor = db.execute(
                "INSERT OR IGNORE INTO messages VALUES (?, 'processing', ?)",
                (message_id, claimed_at),
            )
            if cursor.rowcount == 1:
                return True
            cursor = db.execute(
                "UPDATE messages SET status='processing', claimed_at=? "
                "WHERE id=? AND (status='failed' OR "
                "(status='processing' AND (claimed_at IS NULL OR claimed_at <= ?)))",
                (claimed_at, message_id, claimed_at - MESSAGE_CLAIM_STALE_SECONDS),
            )
        return cursor.rowcount == 1

    def finish_message(self, message_id: str, status: str) -> None:
        with self._database.connect() as db:
            db.execute("UPDATE messages SET status=? WHERE id=?", (status, message_id))
