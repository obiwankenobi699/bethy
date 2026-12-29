"""Structured registry API for the planned local UI.

The Next.js UI talks to a thin localhost service, and that service
needs one contract: every call returns a JSON-ready dict, success is
``{"ok": True, ...}``, failure is
``{"ok": False, "error": {"code": ..., "message": ...}}``, and no
call raises for an expected registry problem (corrupt catalog, unknown
server, bad filter). Unexpected bugs still raise — hiding them would
make the UI lie about its own health.

Payloads reuse the query summaries, so launch arguments and secret
values never cross this boundary; ``requires_env`` stays names-only.
"""

from bethy.config import Settings
from bethy.mcp.health import registry_health, validate_registry_file
from bethy.mcp.query import QueryError, get_server, search_servers
from bethy.mcp.registry import RegistryError, read_registry, set_enabled, set_trust


def _failure(error: Exception) -> dict:
    code = getattr(error, "code", "invalid_request")
    return {"ok": False, "error": {"code": code, "message": str(error)}}


def registry_overview(settings: Settings | None = None, **filters) -> dict:
    """Health, validation, and filtered summaries in one read.

    ``filters`` are the ``search_servers`` keyword filters (query,
    enabled, trust, tool, requires_env).
    """
    health = registry_health(settings)
    if health["status"] == "error" and "error" in health:
        return {
            "ok": False,
            "error": {"code": "registry_error", "message": health["error"]},
            "health": health,
            "validation": validate_registry_file(settings),
            "servers": [],
        }
    try:
        servers = search_servers(read_registry(settings), **filters)
    except (RegistryError, QueryError) as error:
        return {**_failure(error), "health": health, "servers": []}
    return {
        "ok": True,
        "health": health,
        "validation": validate_registry_file(settings),
        "servers": servers,
        "count": len(servers),
    }


def server_detail(name: str, settings: Settings | None = None) -> dict:
    try:
        summary = get_server(read_registry(settings), name)
    except RegistryError as error:
        return _failure(error)
    if summary is None:
        return {
            "ok": False,
            "error": {
                "code": "not_found",
                "message": f"server '{name}' is not registered",
            },
        }
    return {"ok": True, "server": summary}


def update_enabled(
    name: str, enabled: bool, settings: Settings | None = None
) -> dict:
    try:
        return {"ok": True, **set_enabled(name, enabled, settings)}
    except RegistryError as error:
        return _failure(error)


def update_trust(name: str, trust: str, settings: Settings | None = None) -> dict:
    try:
        return {"ok": True, **set_trust(name, trust, settings)}
    except RegistryError as error:
        return _failure(error)
