"""Local configuration and trusted browser site profiles."""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()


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


settings = Settings.from_env()
