"""Read-only memory and system-status payloads for the dashboard.

These builders feed ``bethy/ui_api.py``. They are deliberately
narrower than the objects they inspect:

- **Memory recall is a pure read.** The SQLite file is opened with
  ``mode=ro`` and only when it already exists, so viewing the
  dashboard never creates a data directory or database, never runs a
  migration, and cannot write. Notes are the owner's explicit
  memories, shown only on this machine; each note is truncated to a
  bounded length for display.
- **System status is booleans and names only.** Site *names* are
  shown (the owner picks them in commands), but no site URLs, no
  filesystem paths, no phone numbers, and no credential or token
  values ever leave this module — configuration is reported as
  configured/not-configured, nothing more.
- **Failures are states, not exceptions.** A missing database, a
  corrupt database, or an unparsable sites file comes back as a
  structured ``ok``/``error`` payload the UI can render.
"""

import os
import sqlite3
from pathlib import Path
from urllib.parse import quote, urlparse

from bethy.config import REPO_ROOT, Settings, load_sites
from bethy.store.memories import MAX_RECALL_RESULTS

#: Longest memory search the dashboard accepts. Recall terms are
#: short; anything longer is a caller mistake, not a search.
MAX_MEMORY_QUERY_CHARS = 200

#: Display bound for one memory note. The stored note is untouched;
#: the payload flags truncation so the UI can say so.
MAX_NOTE_CHARS = 2000

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _database_path(settings: Settings) -> Path:
    return settings.data_dir / "bethy.sqlite3"


def _like_pattern(term: str) -> str:
    """Literal-substring LIKE pattern (same semantics as recall)."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def memory_overview(settings: Settings, query: str = "") -> dict:
    """Bounded, read-only memory recall for the dashboard.

    Matching mirrors WhatsApp ``recall``: every query term must be a
    case-insensitive substring, newest first, at most
    ``MAX_RECALL_RESULTS`` notes. An empty query lists the newest
    notes. ``total`` counts all stored notes so the UI can tell
    "no memories yet" from "no matches".
    """
    query = query.strip()
    if len(query) > MAX_MEMORY_QUERY_CHARS:
        return {
            "ok": False,
            "query": "",
            "database_present": _database_path(settings).is_file(),
            "total": 0,
            "count": 0,
            "memories": [],
            "error": {
                "code": "invalid_request",
                "message": (
                    f"memory query is too long "
                    f"(max {MAX_MEMORY_QUERY_CHARS} characters)"
                ),
            },
        }
    path = _database_path(settings)
    if not path.is_file():
        return {
            "ok": True,
            "query": query,
            "database_present": False,
            "total": 0,
            "count": 0,
            "memories": [],
            "error": None,
        }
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
    try:
        uri = f"file:{quote(str(path))}?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=5) as db:
            total = db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            rows = db.execute(sql, params).fetchall()
    except sqlite3.Error:
        return {
            "ok": False,
            "query": query,
            "database_present": True,
            "total": 0,
            "count": 0,
            "memories": [],
            "error": {
                "code": "memory_unavailable",
                "message": (
                    "The local database could not be read. BETHY's "
                    "WhatsApp memory commands use the same file; check "
                    "it before deleting anything."
                ),
            },
        }
    memories = [
        {
            "id": number,
            "note": note[:MAX_NOTE_CHARS],
            "truncated": len(note) > MAX_NOTE_CHARS,
        }
        for number, note in rows
    ]
    return {
        "ok": True,
        "query": query,
        "database_present": True,
        "total": total,
        "count": len(memories),
        "memories": memories,
        "error": None,
    }


def _sites_status(settings: Settings) -> dict:
    present = settings.sites_file.is_file()
    if not present:
        return {
            "configured": False,
            "valid": True,
            "count": 0,
            "names": [],
            "error": None,
        }
    try:
        sites = load_sites(settings.sites_file)
    except Exception:
        # The parse error can quote profile contents; report only
        # that the file needs fixing, never what is inside it.
        return {
            "configured": True,
            "valid": False,
            "count": 0,
            "names": [],
            "error": "sites file could not be parsed; check its JSON and HTTPS URLs",
        }
    names = sorted(sites)
    return {
        "configured": True,
        "valid": True,
        "count": len(names),
        "names": names,
        "error": None,
    }


def _router_status() -> dict:
    binary = REPO_ROOT / "router" / "target" / "release" / "bethy-router"
    override = os.getenv("BETHY_ORCHESTRATOR_BIN", "").strip()
    if override:
        binary = Path(override)
    present = binary.is_file()
    return {
        "policy_present": (REPO_ROOT / "policy.yaml").is_file(),
        "binary_present": present,
        "binary_executable": present and os.access(binary, os.X_OK),
    }


def system_overview(settings: Settings) -> dict:
    """Component configuration state, with no values or paths.

    This answers "what is set up on this machine?" for the status
    page: attendance sites, the Rust router, the personal bridge,
    the Meta Cloud API transport, and local storage. It probes no
    network service and launches nothing, so a component reported
    configured may still be stopped — the UI wording says so.
    """
    bridge_host = urlparse(settings.bridge_url).hostname or ""
    bridge_url_loopback = bridge_host.lower() in _LOOPBACK_HOSTS
    bridge_database_present = settings.bridge_db.is_file()
    owner_configured = bool(settings.allowed_number)
    return {
        "ok": True,
        "sites": _sites_status(settings),
        "router": _router_status(),
        "bridge": {
            "owner_configured": owner_configured,
            "database_present": bridge_database_present,
            "url_loopback": bridge_url_loopback,
            "configured": (
                owner_configured
                and bridge_database_present
                and bridge_url_loopback
            ),
        },
        "whatsapp_cloud": {
            "owner_configured": owner_configured,
            "configured": all(
                (
                    settings.allowed_number,
                    settings.app_secret,
                    settings.verify_token,
                    settings.access_token,
                    settings.phone_number_id,
                )
            ),
        },
        "storage": {
            "data_dir_present": settings.data_dir.is_dir(),
            "database_present": _database_path(settings).is_file(),
        },
        "error": None,
    }
