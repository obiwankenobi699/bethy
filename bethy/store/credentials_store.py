"""Encrypted website credentials, one row per site.

Values arrive already encrypted (see bethy.credentials); this class
only persists the opaque bytes.
"""

from bethy.store.database import Database


class CredentialsStore:
    def __init__(self, database: Database):
        self._database = database

    def save_credentials(self, site: str, username: bytes, password: bytes) -> None:
        with self._database.connect() as db:
            db.execute("INSERT INTO credentials VALUES (?, ?, ?) "
                       "ON CONFLICT(site) DO UPDATE SET username=excluded.username, "
                       "password=excluded.password", (site, username, password))

    def get_credentials(self, site: str) -> tuple[bytes, bytes] | None:
        with self._database.connect() as db:
            row = db.execute("SELECT username, password FROM credentials WHERE site=?", (site,)).fetchone()
        return row
