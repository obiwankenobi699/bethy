"""Connection factory and schema for BETHY's SQLite database.

One SQLite file holds credentials, the message dedupe log and memories
(see the sibling modules). This module owns only the file itself:
creating it with tight permissions, applying additive schema
migrations, and handing out connections. Permissions are repaired
once, here at open time — the previous implementation chmodded the
database file on *every* connection, i.e. on every query (B-39).
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class Database:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Repair the directory mode once, at open time: mkdir's mode is
        # ignored when the directory already exists (B-39).
        data_dir.chmod(0o700)
        self.data_dir = data_dir
        self.path = data_dir / "bethy.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            self._create_schema(db)
        # Tighten the file mode once, now that the file exists, instead
        # of on every connection.
        self.path.chmod(0o600)

    @staticmethod
    def _create_schema(db: sqlite3.Connection) -> None:
        db.execute("CREATE TABLE IF NOT EXISTS credentials "
                   "(site TEXT PRIMARY KEY, username BLOB NOT NULL, password BLOB NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS messages "
                   "(id TEXT PRIMARY KEY, status TEXT NOT NULL, claimed_at REAL)")
        # Additive migration for databases created before claimed_at
        # existed: CREATE TABLE IF NOT EXISTS does not add columns.
        columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
        if "claimed_at" not in columns:
            db.execute("ALTER TABLE messages ADD COLUMN claimed_at REAL")
        db.execute("CREATE TABLE IF NOT EXISTS memories "
                   "(id INTEGER PRIMARY KEY, note TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        try:
            with connection:
                yield connection
        finally:
            connection.close()
