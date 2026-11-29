"""BETHY's local storage, split by domain.

The old bethy.db module kept three unrelated repositories in one
``Store`` class (S-06): encrypted credentials, the message dedupe log,
and user memories — different sensitivity, lifecycles and callers.
They now live in separate modules over one shared Database:

- ``CredentialsStore`` (credentials_store.py)
- ``MessageLog`` (message_log.py)
- ``Memories`` (memories.py)

``Store`` remains as the composing facade the transports and agent
already use: it owns one Database and delegates each operation to the
sub-store responsible for it, so existing call sites keep working
unchanged while new code can depend on a single sub-store.
"""

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
import sqlite3

from bethy.store.credentials_store import CredentialsStore
from bethy.store.database import Database
from bethy.store.memories import MAX_RECALL_RESULTS, Memories
from bethy.store.message_log import MESSAGE_CLAIM_STALE_SECONDS, MessageLog

__all__ = [
    "CredentialsStore",
    "Database",
    "MAX_RECALL_RESULTS",
    "MESSAGE_CLAIM_STALE_SECONDS",
    "Memories",
    "MessageLog",
    "Store",
]


class Store:
    """Facade over the three sub-stores sharing one database file."""

    def __init__(self, data_dir: Path):
        self.database = Database(data_dir)
        self.path = self.database.path
        self.credentials_store = CredentialsStore(self.database)
        self.message_log = MessageLog(self.database)
        self.memories = Memories(self.database)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Borrow a connection to the shared database file.

        Kept for existing callers and tests that run their own queries
        (e.g. inspecting message status); new code should prefer the
        sub-stores' methods.
        """
        with self.database.connect() as connection:
            yield connection

    # -- credentials (delegated to CredentialsStore) -------------------
    def save_credentials(self, site: str, username: bytes, password: bytes) -> None:
        self.credentials_store.save_credentials(site, username, password)

    def get_credentials(self, site: str) -> tuple[bytes, bytes] | None:
        return self.credentials_store.get_credentials(site)

    # -- message dedupe (delegated to MessageLog) ----------------------
    def claim_message(self, message_id: str, *, now: float | None = None) -> bool:
        return self.message_log.claim_message(message_id, now=now)

    def finish_message(self, message_id: str, status: str) -> None:
        self.message_log.finish_message(message_id, status)

    # -- memories (delegated to Memories) ------------------------------
    def remember(self, note: str) -> int:
        return self.memories.remember(note)

    def recall(self, query: str = "") -> list[tuple[int, str]]:
        return self.memories.recall(query)

    def forget(self, number: int) -> bool:
        return self.memories.forget(number)
