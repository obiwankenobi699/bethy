"""Small SQLite store for encrypted credentials and message deduplication."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class Store:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = data_dir / "bethy.sqlite3"
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS credentials "
                       "(site TEXT PRIMARY KEY, username BLOB NOT NULL, password BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS messages "
                       "(id TEXT PRIMARY KEY, status TEXT NOT NULL)")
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

    def claim_message(self, message_id: str) -> bool:
        with self.connect() as db:
            cursor = db.execute("INSERT OR IGNORE INTO messages VALUES (?, 'processing')", (message_id,))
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
