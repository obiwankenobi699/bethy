"""Small SQLite store for encrypted credentials and message deduplication."""

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

#: A message claimed as 'processing' for longer than this is assumed to
#: belong to a process that crashed or was restarted before it could call
#: finish_message(), and may be claimed again (B-02).
MESSAGE_CLAIM_STALE_SECONDS = 10 * 60


class Store:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = data_dir / "bethy.sqlite3"
        with self.connect() as db:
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
        self.path.chmod(0o600)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def save_credentials(self, site: str, username: bytes, password: bytes) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO credentials VALUES (?, ?, ?) "
                       "ON CONFLICT(site) DO UPDATE SET username=excluded.username, "
                       "password=excluded.password", (site, username, password))

    def get_credentials(self, site: str) -> tuple[bytes, bytes] | None:
        with self.connect() as db:
            row = db.execute("SELECT username, password FROM credentials WHERE site=?", (site,)).fetchone()
        return row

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
        with self.connect() as db:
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
        with self.connect() as db:
            db.execute("UPDATE messages SET status=? WHERE id=?", (status, message_id))

    def remember(self, note: str) -> int:
        with self.connect() as db:
            cursor = db.execute("INSERT INTO memories(note) VALUES (?)", (note,))
        return cursor.lastrowid

    def recall(self, query: str = "") -> list[tuple[int, str]]:
        with self.connect() as db:
            rows = db.execute("SELECT id, note FROM memories ORDER BY id DESC").fetchall()
        terms = query.casefold().split()
        return [(number, note) for number, note in rows
                if all(term in note.casefold() for term in terms)][:10]

    def forget(self, number: int) -> bool:
        with self.connect() as db:
            cursor = db.execute("DELETE FROM memories WHERE id=?", (number,))
        return cursor.rowcount == 1
