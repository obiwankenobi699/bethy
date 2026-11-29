"""Local MCP server for BETHY's tools.

Not read-only: check_attendance logs in to the configured site with
the owner's stored credentials — a state-changing action on that
site — gated by the same policy as the WhatsApp path (the old
"read-only capabilities" docstring hid exactly that, N-10).
list_sites and recall_memory only read local state.
"""

import asyncio

from mcp.server import MCPServer

from bethy.config import load_settings, load_sites
from bethy.dispatch import handle_action
from bethy.store import Store

mcp = MCPServer("BETHY")


@mcp.tool()
def list_sites() -> list[str]:
    """List configured site profiles available for attendance lookup."""
    settings = load_settings()
    return sorted(load_sites(settings.sites_file))


@mcp.tool()
async def check_attendance(site: str) -> str:
    """Read attendance from a configured site using its locally stored login."""
    settings = load_settings()
    sites = load_sites(settings.sites_file)
    if site not in sites:
        return "Unknown site. Use list_sites to see configured profiles."
    # Structured dispatch (B-14): the same dispatch core the WhatsApp
    # transports use, called with the canonical action directly. The
    # policy decision, credential handling, attendance read and reply
    # text are the WhatsApp path's — no chat text is fabricated to be
    # re-parsed by the router, and failures come back as the same
    # actionable messages instead of raw tool errors.
    store = await asyncio.to_thread(Store, settings.data_dir)
    return await handle_action("attendance.check", site, sites, store)


@mcp.tool()
async def recall_memory(query: str = "") -> str:
    """Search explicit local memory notes; credentials are never returned."""
    settings = load_settings()
    store = await asyncio.to_thread(Store, settings.data_dir)
    return await handle_action("memory.recall", query, {}, store)


if __name__ == "__main__":
    mcp.run()
