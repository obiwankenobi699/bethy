"""Local MCP server exposing BETHY's existing read-only capabilities."""

from mcp.server import MCPServer

from bethy.browser import read_attendance
from bethy.config import load_sites, settings
from bethy.credentials import get_login
from bethy.db import Store

mcp = MCPServer("BETHY")


@mcp.tool()
def list_sites() -> list[str]:
    """List configured site profiles available for attendance lookup."""
    return sorted(load_sites(settings.sites_file))


@mcp.tool()
async def check_attendance(site: str) -> str:
    """Read attendance from a configured site using its locally stored login."""
    sites = load_sites(settings.sites_file)
    if site not in sites:
        return "Unknown site. Use list_sites to see configured profiles."
    login = get_login(Store(settings.data_dir), site)
    if login is None:
        return "No saved login for this site. Add it locally with bethy-credentials."
    return await read_attendance(sites[site], *login)


@mcp.tool()
def recall_memory(query: str = "") -> list[str]:
    """Search explicit local memory notes; credentials are never returned."""
    return [note for _, note in Store(settings.data_dir).recall(query)]


if __name__ == "__main__":
    mcp.run()
