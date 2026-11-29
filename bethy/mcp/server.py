"""Local MCP server exposing BETHY's existing read-only capabilities."""

from mcp.server import MCPServer

from bethy.browser import AttendanceError, read_attendance
from bethy.config import load_settings, load_sites
from bethy.credentials import CredentialError, get_login
from bethy.orchestrator import router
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
    plan = await router.plan(f"check attendance {site}", list(sites))
    if plan["action"] != "attendance" or plan["argument"] != site or plan["decision"] != "ALLOW":
        return "Attendance access is blocked by policy."
    try:
        login = get_login(Store(settings.data_dir), site, settings)
    except CredentialError as error:
        # Same actionable, secret-free message the WhatsApp path gives
        # (B-12), instead of a raw cryptography traceback as a tool error.
        return str(error)
    if login is None:
        return "No saved login for this site. Add it locally with bethy-credentials."
    try:
        return await read_attendance(sites[site], *login)
    except AttendanceError as error:
        # Same diagnosable, secret-free message the WhatsApp path
        # gives (B-08), instead of a raw Playwright tool error.
        return str(error)


@mcp.tool()
async def recall_memory(query: str = "") -> list[str]:
    """Search explicit local memory notes; credentials are never returned."""
    settings = load_settings()
    plan = await router.plan("recall " + query, [])
    if plan["action"] != "recall" or plan["decision"] != "ALLOW":
        return []
    return [note for _, note in Store(settings.data_dir).recall(query)]


if __name__ == "__main__":
    mcp.run()
