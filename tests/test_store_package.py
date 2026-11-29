"""Tests for the store package split (piece 7, B-13/B-39, S-06).

Pins: bethy.db remains a working import path for the same Store class;
the sub-stores work independently over a shared Database; recall is
filtered/limited in SQL with the same observable semantics as the old
load-all-and-filter-in-Python implementation; and the database file is
chmodded once at open time, not on every operation.
"""

import os
import stat

from bethy.db import Store as StoreViaDb
from bethy.store import (
    CredentialsStore,
    Database,
    Memories,
    MessageLog,
    Store,
)


def test_db_module_reexports_the_same_store_class():
    assert StoreViaDb is Store


def test_sub_stores_work_independently(tmp_path):
    database = Database(tmp_path / "data")
    credentials = CredentialsStore(database)
    messages = MessageLog(database)
    memories = Memories(database)

    credentials.save_credentials("college", b"enc-user", b"enc-pass")
    assert credentials.get_credentials("college") == (b"enc-user", b"enc-pass")

    assert messages.claim_message("m1") is True
    assert messages.claim_message("m1") is False
    messages.finish_message("m1", "done")

    number = memories.remember("a note")
    assert memories.recall("note") == [(number, "a note")]
    assert memories.forget(number) is True


def test_store_facade_shares_one_database_with_sub_stores(store: Store):
    store.save_credentials("college", b"u", b"p")
    assert store.credentials_store.get_credentials("college") == (b"u", b"p")
    number = store.remember("shared note")
    assert store.memories.recall("shared") == [(number, "shared note")]
    assert store.message_log.claim_message("m9") is True
    assert store.claim_message("m9") is False


def test_recall_limits_to_ten_newest_matches_in_sql(store: Store):
    for index in range(15):
        store.remember(f"lecture notes part {index}")
    store.remember("unrelated")
    results = store.recall("lecture notes")
    assert len(results) == 10
    numbers = [number for number, _ in results]
    assert numbers == sorted(numbers, reverse=True)
    assert results[0][1] == "lecture notes part 14"


def test_recall_requires_all_terms(store: Store):
    store.remember("college library timings")
    store.remember("college canteen menu")
    store.remember("library card renewal")
    results = store.recall("college library")
    assert [note for _, note in results] == ["college library timings"]


def test_recall_treats_like_wildcards_literally(store: Store):
    store.remember("battery at 100% today")
    store.remember("over 1000 steps today")
    store.remember("file a_b is here")
    store.remember("file acb is here")
    assert [n for _, n in store.recall("100%")] == ["battery at 100% today"]
    assert [n for _, n in store.recall("a_b")] == ["file a_b is here"]


def test_database_file_is_not_chmodded_on_every_operation(store: Store):
    # B-39: permissions are set once when the Database is opened. If a
    # later operation chmodded again (the old connect() behaviour), a
    # mode changed after open would be silently reset.
    store.path.chmod(0o644)
    store.remember("anything")
    store.claim_message("m-perm")
    store.recall("anything")
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o644


def test_fresh_database_file_and_dir_have_tight_permissions(tmp_path):
    data_dir = tmp_path / "fresh"
    store = Store(data_dir)
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(data_dir).st_mode) == 0o700
