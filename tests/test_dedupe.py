"""Characterisation tests for Store message deduplication (bethy/db.py).

These pin the claim/finish lifecycle that the transports in main.py and
bridge.py rely on: a fresh ID can be claimed once, a second claim for the
same ID is refused, and finish_message records the terminal status.
"""

from bethy.db import Store


def _status(store: Store, message_id: str) -> str | None:
    with store.connect() as db:
        row = db.execute(
            "SELECT status FROM messages WHERE id=?", (message_id,)
        ).fetchone()
    return row[0] if row else None


def test_fresh_claim_succeeds(store):
    assert store.claim_message("m1") is True
    assert _status(store, "m1") == "processing"


def test_duplicate_claim_blocked_while_processing(store):
    assert store.claim_message("m1") is True
    assert store.claim_message("m1") is False


def test_claims_are_independent_per_message_id(store):
    assert store.claim_message("m1") is True
    assert store.claim_message("m2") is True


def test_finish_message_records_done(store):
    store.claim_message("m1")
    store.finish_message("m1", "done")
    assert _status(store, "m1") == "done"


def test_finish_message_records_failed(store):
    store.claim_message("m1")
    store.finish_message("m1", "failed")
    assert _status(store, "m1") == "failed"


def test_finished_done_message_is_not_reclaimable(store):
    # A completed message must never be processed twice.
    store.claim_message("m1")
    store.finish_message("m1", "done")
    assert store.claim_message("m1") is False
