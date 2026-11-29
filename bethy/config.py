"""Local configuration and trusted browser site profiles.

Settings are loaded explicitly with load_settings(): importing this
module has no side effects — no .env read and no environment snapshot —
so entry points and tests decide when configuration is read (B-11).
The module-level ``settings`` name still resolves for backwards
compatibility, but lazily, on first access; new code must call
load_settings() and pass the result in.
"""

import json
import os
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

#: The repository checkout root. Relative configuration paths are
#: resolved against it, never against the caller's working directory.
REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Site:
    name: str
    login_url: str
    username_selector: str
    password_selector: str
    submit_selector: str
    attendance_url: str
    attendance_selector: str


def load_sites(path: Path) -> dict[str, Site]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text())
    sites = {}
    for name, fields in raw.items():
        if not name.isidentifier() or not isinstance(fields, dict):
            raise ValueError(f"Invalid site profile: {name}")
        site = Site(name=name, **fields)
        for url in (site.login_url, site.attendance_url):
            parsed = urlparse(url)
            if parsed.scheme != "https" or not parsed.hostname:
                raise ValueError(f"Site {name} needs HTTPS URLs")
        sites[name] = site
    return sites


@dataclass(frozen=True)
class Settings:
    allowed_number: str
    app_secret: str
    verify_token: str
    access_token: str
    phone_number_id: str
    api_version: str
    secret_key: str
    data_dir: Path
    sites_file: Path
    bridge_db: Path
    bridge_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            allowed_number=os.getenv("ALLOWED_NUMBER", "").lstrip("+"),
            app_secret=os.getenv("WHATSAPP_APP_SECRET", ""),
            verify_token=os.getenv("WHATSAPP_VERIFY_TOKEN", ""),
            access_token=os.getenv("WHATSAPP_ACCESS_TOKEN", ""),
            phone_number_id=os.getenv("WHATSAPP_PHONE_NUMBER_ID", ""),
            api_version=os.getenv("WHATSAPP_API_VERSION", "v24.0"),
            secret_key=os.getenv("BETHY_SECRET_KEY", ""),
            data_dir=Path(os.getenv("BETHY_DATA_DIR", "data")),
            sites_file=Path(os.getenv("BETHY_SITES_FILE", "sites.json")),
            bridge_db=Path(os.getenv("WHATSAPP_BRIDGE_DB", "")),
            bridge_url=os.getenv("WHATSAPP_BRIDGE_URL", "http://127.0.0.1:8080"),
        )

    def require_whatsapp(self) -> None:
        fields = (self.allowed_number, self.app_secret, self.verify_token,
                  self.access_token, self.phone_number_id)
        if not all(fields):
            raise ValueError("Set ALLOWED_NUMBER and all WHATSAPP_* credentials in .env")

    def require_bridge(self) -> None:
        parsed = urlparse(self.bridge_url)
        if not self.allowed_number or not self.bridge_db.is_file():
            raise ValueError("Set ALLOWED_NUMBER and an existing WHATSAPP_BRIDGE_DB in .env")
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("WHATSAPP_BRIDGE_URL must be a local HTTP address")


def _resolve_against_repo_root(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


def load_settings() -> Settings:
    """Read the .env file and build Settings from the environment.

    The .env at the repository root is preferred, so running an entry
    point from another working directory behaves the same as running
    it from the checkout; otherwise python-dotenv's usual discovery
    applies. Relative data, sites and bridge-database paths are then
    resolved against the repository root, not the caller's CWD —
    previously, whichever directory a command happened to be run from
    silently decided which .env, database and registry were used
    (B-11). Environment variable names, defaults and the .env /
    sites.json formats are unchanged.
    """
    repo_env = REPO_ROOT / ".env"
    if repo_env.is_file():
        load_dotenv(repo_env)
    else:
        load_dotenv()
    settings = Settings.from_env()
    return replace(
        settings,
        data_dir=_resolve_against_repo_root(settings.data_dir),
        sites_file=_resolve_against_repo_root(settings.sites_file),
        bridge_db=(
            settings.bridge_db
            if str(settings.bridge_db) in {"", "."}
            else _resolve_against_repo_root(settings.bridge_db)
        ),
    )


_cached_settings: Settings | None = None


def __getattr__(name: str) -> Settings:
    """Backwards-compatible lazy ``settings`` accessor.

    ``from bethy.config import settings`` keeps working, but the object
    is built on first access — not at import time — and cached. New
    code should call load_settings() explicitly instead.
    """
    if name == "settings":
        global _cached_settings
        if _cached_settings is None:
            _cached_settings = load_settings()
        return _cached_settings
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
