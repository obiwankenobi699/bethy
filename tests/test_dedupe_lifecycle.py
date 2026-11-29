"""Dedupe lifecycle tests (B-02): crashed and failed claims are retryable.

Before the fix, a message claimed as 'processing' by a process that then
crashed was refused forever, and a 'failed' message could never be
retried on redelivery. These tests pin the repaired lifecycle.
"""

import time

from bethy.db import MESSAGE_CLAIM_STALE_SECONDS, Store


def _backdate_claim(store: Store, message_id: str, seconds: float) -> None:
    with store.connect() as db:
        db.execute(
            "UPDATE messages SET claimed_at=? WHERE id=?",
            (time.time() - seconds, message_id),
        )


def _status(store: Store, message_id: str) -> str | None:
    with store.connect() as db:
        row = db.execute(
            "SELECT status FROM messages WHERE id=?", (message_id,)
        ).fetchone()
    return row[0] if row else None


def test_fresh_processing_claim_is_not_reclaimable(store: Store):
    assert store.claim_message("m1") is True
    _backdate_claim(store, "m1", MESSAGE_CLAIM_STALE_SECONDS - 60)
    assert store.claim_message("m1") is False


def test_stale_processing_claim_is_reclaimable(store: Store):
    # Simulate a crash: claim, never finish, claim goes stale.
    assert store.claim_message("m1") is True
    _backdate_claim(store, "m1", MESSAGE_CLAIM_STALE_SECONDS + 60)
    assert store.claim_message("m1") is True
    assert _status(store, "m1") == "processing"
    # The reclaim refreshes claimed_at, so an immediate retry is blocked.
    assert store.claim_message("m1") is False


def test_failed_message_is_reclaimable_on_redelivery(store: Store):
    assert store.claim_message("m1") is True
    store.finish_message("m1", "failed")
    assert store.claim_message("m1") is True
    assert _status(store, "m1") == "processing"


def test_reclaimed_message_can_finish_done(store: Store):
    assert store.claim_message("m1") is True
    _backdate_claim(store, "m1", MESSAGE_CLAIM_STALE_SECONDS + 60)
    assert store.claim_message("m1") is True
    store.finish_message("m1", "done")
    assert _status(store, "m1") == "done"
    assert store.claim_message("m1") is False


def test_legacy_row_without_claimed_at_is_reclaimable(tmp_path):
    # Build a database in the pre-fix schema (no claimed_at column),
    # with a row stuck in 'processing', then open it with the new code.
    import sqlite3

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    connection = sqlite3.connect(data_dir / "bethy.sqlite3")
    connection.execute(
        "CREATE TABLE messages (id TEXT PRIMARY KEY, status TEXT NOT NULL)"
    )
    connection.execute("INSERT INTO messages VALUES ('old1', 'processing')")
    connection.commit()
    connection.close()

    store = Store(data_dir)
    assert store.claim_message("old1") is True
