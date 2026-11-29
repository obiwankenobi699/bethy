"""Explicit memory notes the owner asked BETHY to remember.

Recall filters in SQL: the previous implementation loaded the entire
memories table and filtered in Python, so every recall cost grew with
the total number of memories ever saved (B-13). The observable
semantics are unchanged: a note matches when *every* query term is a
case-insensitive substring of it, results are newest first, and at
most MAX_RECALL_RESULTS are returned.
"""

from bethy.store.database import Database

MAX_RECALL_RESULTS = 10


def _like_pattern(term: str) -> str:
    """Build a LIKE pattern that matches *term* as a literal substring.

    LIKE wildcards in the term itself must not act as wildcards — the
    semantics being preserved are a plain substring test — so %, _ and
    the escape character are escaped, for use with ESCAPE '\\'.
    """
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class Memories:
    def __init__(self, database: Database):
        self._database = database

    def remember(self, note: str) -> int:
        with self._database.connect() as db:
            cursor = db.execute("INSERT INTO memories(note) VALUES (?)", (note,))
        return cursor.lastrowid

    def recall(self, query: str = "") -> list[tuple[int, str]]:
        terms = query.casefold().split()
        sql = "SELECT id, note FROM memories"
        params: list = []
        if terms:
            conditions = " AND ".join(
                "LOWER(note) LIKE ? ESCAPE '\\'" for _ in terms
            )
            sql += f" WHERE {conditions}"
            params = [_like_pattern(term) for term in terms]
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(MAX_RECALL_RESULTS)
        with self._database.connect() as db:
            rows = db.execute(sql, params).fetchall()
        return [(number, note) for number, note in rows]

    def forget(self, number: int) -> bool:
        with self._database.connect() as db:
            cursor = db.execute("DELETE FROM memories WHERE id=?", (number,))
        return cursor.rowcount == 1
