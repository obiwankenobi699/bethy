"""Localhost HTTP API for the BETHY web dashboard (``apps/web``).

The Next.js UI is a server-rendered observer panel; it never reads the
registry file or the credential store itself. This thin service is the
only bridge, and it is deliberately narrow:

- **Loopback only.** ``main()`` refuses to bind anything but a loopback
  address, and every request must carry a loopback ``Host`` header, so
  a DNS-rebinding page in the owner's browser cannot reach it either.
  There is no CORS: the browser never calls this service directly.
- **Read-only.** Only ``GET`` routes exist: registry overview/detail,
  memory recall, and system configuration status. Registry mutations
  stay on the ``bethy-registry`` CLI paths for now, and memory
  remember/forget stay on WhatsApp.
- **No secrets, no local paths.** Payloads come from
  :mod:`bethy.mcp.api` (launch arguments withheld, ``requires_env``
  names only) and are then scrubbed of filesystem-path fields
  (``registry_path``, validation ``path``) before they leave the
  process. Credential values are never loaded here at all.
"""

import ipaddress
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from bethy.config import Settings, load_settings
from bethy.mcp.api import registry_overview, server_detail
from bethy.ui_status import memory_overview, system_overview

#: Fields that describe this machine's filesystem layout. The dashboard
#: does not need them, so they never cross the HTTP boundary.
_PATH_FIELDS = frozenset({"registry_path", "path"})

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

#: Longest registry filter value the dashboard API accepts. The web
#: layer already truncates at this bound; enforcing it here too means
#: a direct local caller gets a structured 400 instead of an
#: unbounded search string.
MAX_FILTER_CHARS = 128


def _scrub(value):
    """Recursively drop path fields from a JSON-ready payload."""
    if isinstance(value, dict):
        return {
            key: _scrub(item)
            for key, item in value.items()
            if key not in _PATH_FIELDS
        }
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    return value


def _host_is_loopback(host_header: str | None) -> bool:
    if not host_header:
        return False
    host = host_header.strip().lower()
    if host.startswith("["):  # [::1]:8765
        host = host[1:].split("]", 1)[0]
    else:
        host = host.split(":", 1)[0]
    if host in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the dashboard API app. Settings load lazily on first use
    when not supplied, so importing this module reads no config."""
    app = FastAPI(title="BETHY local UI API", docs_url=None, redoc_url=None)
    resolved: dict[str, Settings] = {}

    def get_settings() -> Settings:
        if settings is not None:
            return settings
        if "value" not in resolved:
            resolved["value"] = load_settings()
        return resolved["value"]

    @app.middleware("http")
    async def loopback_host_only(request: Request, call_next):
        if not _host_is_loopback(request.headers.get("host")):
            return JSONResponse(
                status_code=403,
                content={
                    "ok": False,
                    "error": {
                        "code": "forbidden_host",
                        "message": "BETHY UI API only answers loopback hosts",
                    },
                },
                headers={
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def structured_http_error(request: Request, exc) -> JSONResponse:
        # Unknown routes and wrong methods get the same ok/error
        # shape as every other dashboard response, never FastAPI's
        # default {"detail": ...} body the web client cannot render.
        code = "not_found" if exc.status_code == 404 else "invalid_request"
        if exc.status_code == 405:
            code = "method_not_allowed"
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "ok": False,
                "error": {
                    "code": code,
                    "message": (
                        "route not found"
                        if exc.status_code == 404
                        else "method not allowed; the dashboard API is read-only"
                        if exc.status_code == 405
                        else "invalid request"
                    ),
                },
            },
            headers=getattr(exc, "headers", None) or {},
        )

    @app.get("/api/health")
    def health() -> dict:
        overview = registry_overview(get_settings())
        return {
            "ok": overview["ok"],
            "service": "bethy-ui-api",
            "registry_status": overview["health"]["status"],
            "counts": overview["health"]["counts"],
        }

    @app.get("/api/registry")
    def registry(
        q: str | None = None,
        enabled: bool | None = None,
        trust: str | None = None,
        tool: str | None = None,
        requires_env: str | None = None,
    ) -> JSONResponse:
        for value in (q, trust, tool, requires_env):
            if value is not None and len(value) > MAX_FILTER_CHARS:
                return JSONResponse(
                    status_code=400,
                    content={
                        "ok": False,
                        "error": {
                            "code": "invalid_request",
                            "message": (
                                "registry filter is too long "
                                f"(max {MAX_FILTER_CHARS} characters)"
                            ),
                        },
                        "servers": [],
                        "count": 0,
                    },
                )
        filters = {
            key: value
            for key, value in {
                "query": q,
                "enabled": enabled,
                "trust": trust,
                "tool": tool,
                "requires_env": requires_env,
            }.items()
            if value is not None
        }
        overview = _scrub(registry_overview(get_settings(), **filters))
        # A corrupt registry is a dashboard state, not a transport
        # failure: the payload carries health + the structured error so
        # the UI can render its degraded view. A bad filter is the
        # caller's mistake and gets a 400.
        status = 200
        if not overview["ok"] and overview.get("error", {}).get("code") not in {
            "registry_error",
            None,
        }:
            status = 400
        return JSONResponse(status_code=status, content=overview)

    @app.get("/api/memory")
    def memory(q: str = "") -> JSONResponse:
        body = memory_overview(get_settings(), q)
        # An overlong query is the caller's mistake (400); a missing
        # or unreadable database is a dashboard state (200) the UI
        # renders as an explicit empty/error panel.
        status = (
            400
            if not body["ok"]
            and body.get("error", {}).get("code") == "invalid_request"
            else 200
        )
        return JSONResponse(status_code=status, content=body)

    @app.get("/api/system")
    def system() -> JSONResponse:
        # Booleans and site names only; see bethy/ui_status.py.
        return JSONResponse(content=system_overview(get_settings()))

    @app.get("/api/registry/{name}")
    def registry_server(name: str) -> JSONResponse:
        detail = _scrub(server_detail(name, get_settings()))
        status = 200 if detail["ok"] else 404
        return JSONResponse(status_code=status, content=detail)

    return app


def _bind_address() -> tuple[str, int]:
    host = os.getenv("BETHY_UI_API_HOST", DEFAULT_HOST).strip()
    if not _host_is_loopback(host):
        raise ValueError(
            "BETHY_UI_API_HOST must be a loopback address "
            f"(got {host!r}); the dashboard API is local-only by design"
        )
    raw_port = os.getenv("BETHY_UI_API_PORT", str(DEFAULT_PORT)).strip()
    try:
        port = int(raw_port)
    except ValueError:
        raise ValueError(
            f"BETHY_UI_API_PORT must be a number (got {raw_port!r})"
        ) from None
    if not 1 <= port <= 65535:
        raise ValueError(f"BETHY_UI_API_PORT out of range: {port}")
    return host, port


def main() -> None:
    """Console entry point: ``bethy-ui-api`` (loopback bind only)."""
    import uvicorn

    host, port = _bind_address()
    uvicorn.run(create_app(), host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
