"""Search, filter, and summarize registry entries.

This is the read surface the CLI ``list``/``show`` commands and the
planned local UI share. It is a pure read over an already-validated
registry document: it never launches a server, never writes, and its
summaries are safe to show in a browser or a log — launch arguments
(which can carry local paths) are excluded, and ``requires_env`` is
reported as variable *names* only, never values.
"""

from bethy.mcp.health import default_trust
from bethy.mcp.validation import TRUST_LEVELS


class QueryError(ValueError):
    """A search/filter request that cannot be honoured as asked."""


def summarize_server(name: str, entry: dict) -> dict:
    """One entry, defaults explicit, launch arguments withheld."""
    return {
        "name": name,
        "command": entry.get("command"),
        "transport": entry.get("transport", "stdio"),
        "enabled": entry.get("enabled", True),
        "trust": default_trust(name, entry),
        "requires_env": list(entry.get("requires_env", [])),
        "tools": list(entry.get("tools", [])),
        "description": entry.get("description"),
        "source": entry.get("source"),
    }


def _matches(name: str, entry: dict, needle: str) -> bool:
    haystacks = [name, entry.get("description") or ""]
    haystacks.extend(entry.get("tools", []))
    return any(needle in text.lower() for text in haystacks)


def search_servers(
    registry: dict,
    *,
    query: str | None = None,
    enabled: bool | None = None,
    trust: str | None = None,
    tool: str | None = None,
    requires_env: str | None = None,
) -> list[dict]:
    """Summaries of entries matching every given filter, name-sorted.

    ``query`` is a case-insensitive substring over name, description,
    and tool names. Unknown trust levels raise QueryError instead of
    silently matching nothing — a typo must not look like an empty
    catalog.
    """
    if trust is not None and trust not in TRUST_LEVELS:
        raise QueryError(
            f"unknown trust level {trust!r} "
            f"(choose from {', '.join(sorted(TRUST_LEVELS))})"
        )
    needle = query.strip().lower() if query else None
    results = []
    for name, entry in sorted(registry.get("servers", {}).items()):
        summary = summarize_server(name, entry)
        if enabled is not None and summary["enabled"] is not enabled:
            continue
        if trust is not None and summary["trust"] != trust:
            continue
        if tool is not None and tool not in summary["tools"]:
            continue
        if requires_env is not None and requires_env not in summary["requires_env"]:
            continue
        if needle and not _matches(name, entry, needle):
            continue
        results.append(summary)
    return results


def get_server(registry: dict, name: str) -> dict | None:
    """Summary for one server, or None when it is not registered."""
    entry = registry.get("servers", {}).get(name)
    if entry is None:
        return None
    return summarize_server(name, entry)
