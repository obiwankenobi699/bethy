"""Settings loading tests (B-11): explicit, CWD-independent, current.

Before the fix, bethy.config built a global Settings at import time
from whichever .env the caller's working directory happened to find,
and relative paths (data dir, sites file) were resolved against that
same working directory. These tests pin the repaired behaviour:
load_settings() reads the environment as it is *now*, relative paths
resolve against the repository root, env names/defaults are unchanged,
and the validation helpers raise clear errors for missing values.
"""

from pathlib import Path

import pytest

import bethy.config as config
from bethy.config import REPO_ROOT, Settings, load_settings

ENV_KEYS = [
    "ALLOWED_NUMBER",
    "WHATSAPP_APP_SECRET",
    "WHATSAPP_VERIFY_TOKEN",
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_API_VERSION",
    "BETHY_SECRET_KEY",
    "BETHY_DATA_DIR",
    "BETHY_SITES_FILE",
    "WHATSAPP_BRIDGE_DB",
    "WHATSAPP_BRIDGE_URL",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def _settings(**overrides) -> Settings:
    values = dict(
        allowed_number="",
        app_secret="",
        verify_token="",
        access_token="",
        phone_number_id="",
        api_version="v24.0",
        secret_key="",
        data_dir=Path("data"),
        sites_file=Path("sites.json"),
        bridge_db=Path(""),
        bridge_url="http://127.0.0.1:8080",
    )
    values.update(overrides)
    return Settings(**values)


def test_load_settings_reflects_the_current_environment(monkeypatch):
    # Settings are not frozen at import time: a changed environment is
    # picked up by the next explicit load.
    monkeypatch.setenv("ALLOWED_NUMBER", "111")
    assert load_settings().allowed_number == "111"
    monkeypatch.setenv("ALLOWED_NUMBER", "+222")
    # The leading '+' is stripped, exactly as Settings.from_env always did.
    assert load_settings().allowed_number == "222"


def test_load_settings_does_not_depend_on_the_working_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("BETHY_DATA_DIR", "data")
    monkeypatch.setenv("BETHY_SITES_FILE", "sites.json")
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    assert settings.data_dir == REPO_ROOT / "data"
    assert settings.sites_file == REPO_ROOT / "sites.json"


def test_load_settings_keeps_absolute_paths(monkeypatch, tmp_path):
    target = tmp_path / "elsewhere"
    monkeypatch.setenv("BETHY_DATA_DIR", str(target))
    assert load_settings().data_dir == target


def test_defaults_are_unchanged():
    settings = Settings.from_env()
    assert settings.allowed_number == ""
    assert settings.api_version == "v24.0"
    assert settings.bridge_url == "http://127.0.0.1:8080"
    assert settings.data_dir == Path("data")
    assert settings.sites_file == Path("sites.json")


def test_backwards_compatible_settings_accessor_is_lazy_and_cached():
    first = config.settings
    assert isinstance(first, Settings)
    assert config.settings is first


def test_require_whatsapp_raises_a_clear_error_for_missing_values():
    with pytest.raises(ValueError, match="Set ALLOWED_NUMBER and all WHATSAPP_"):
        _settings().require_whatsapp()


def test_require_whatsapp_accepts_a_complete_configuration():
    complete = _settings(
        allowed_number="919876543210",
        app_secret="secret",
        verify_token="token",
        access_token="access",
        phone_number_id="12345",
    )
    complete.require_whatsapp()


def test_require_bridge_raises_a_clear_error_without_a_bridge_db():
    with pytest.raises(ValueError, match="existing WHATSAPP_BRIDGE_DB"):
        _settings(allowed_number="919876543210").require_bridge()


def test_require_bridge_rejects_a_non_local_url(tmp_path):
    bridge_db = tmp_path / "messages.db"
    bridge_db.write_bytes(b"")
    settings = _settings(
        allowed_number="919876543210",
        bridge_db=bridge_db,
        bridge_url="https://example.com:8080",
    )
    with pytest.raises(ValueError, match="must be a local HTTP address"):
        settings.require_bridge()


def test_require_bridge_accepts_a_local_configuration(tmp_path):
    bridge_db = tmp_path / "messages.db"
    bridge_db.write_bytes(b"")
    settings = _settings(allowed_number="919876543210", bridge_db=bridge_db)
    settings.require_bridge()
