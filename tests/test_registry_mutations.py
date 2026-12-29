"""Tests for enable/disable and trust mutations."""

import json
import sys

import pytest

from bethy.config import Settings
from bethy.mcp import registry
from bethy.mcp.health import registry_health
from bethy.mcp.registry import (
    RegistryError,
    ServerNotFoundError,
    read_registry,
    set_enabled,
    set_trust,
    write_registry,
)


@pytest.fixture()
def settings(tmp_path):
    return Settings(
        allowed_number="",
        app_secret="",
        verify_token="",
        access_token="",
        phone_number_id="",
        api_version="v24.0",
        secret_key="",
        data_dir=tmp_path,
        sites_file=tmp_path / "sites.json",
        bridge_db=tmp_path / "bridge.db",
        bridge_url="http://127.0.0.1:8080",
    )


@pytest.fixture(autouse=True)
def catalog(settings):
    write_registry(
        {
            "servers": {
                "bethy": {"command": sys.executable, "args": ["-m", "bethy.mcp.server"]},
                "mine": {"command": "/bin/true", "args": [], "trust": "untrusted"},
            }
        },
        settings,
    )


def test_disable_and_enable_round_trip(settings):
    assert set_enabled("mine", False, settings) == {
        "name": "mine",
        "enabled": False,
        "changed": True,
    }
    # Idempotent: no rewrite, reported as unchanged.
    assert set_enabled("mine", False, settings)["changed"] is False
    assert read_registry(settings)["servers"]["mine"]["enabled"] is False
    assert registry_health(settings)["counts"]["disabled"] == 1
    assert set_enabled("mine", True, settings)["changed"] is True
    assert read_registry(settings)["servers"]["mine"]["enabled"] is True


def test_builtin_may_be_disabled_but_not_retrusted(settings):
    assert set_enabled("bethy", False, settings)["changed"] is True
    with pytest.raises(RegistryError, match="fixed"):
        set_trust("bethy", "local", settings)
    with pytest.raises(RegistryError, match="only the built-in"):
        set_trust("mine", "builtin", settings)


def test_trust_promotion_is_explicit_and_persisted(settings):
    assert set_trust("mine", "local", settings)["changed"] is True
    assert set_trust("mine", "local", settings)["changed"] is False
    assert read_registry(settings)["servers"]["mine"]["trust"] == "local"
    with pytest.raises(RegistryError, match="unknown trust"):
        set_trust("mine", "kinda", settings)


def test_missing_server_is_typed_not_found(settings):
    with pytest.raises(ServerNotFoundError) as error:
        set_enabled("ghost", True, settings)
    assert error.value.code == "not_found"


def test_cli_disable_and_trust_json(monkeypatch, settings, capsys):
    for argv in (["disable", "mine", "--json"], ["trust", "mine", "local", "--json"]):
        monkeypatch.setattr(registry, "load_settings", lambda: settings)
        monkeypatch.setattr(sys, "argv", ["bethy-registry", *argv])
        registry.main()
    lines = capsys.readouterr().out
    assert '"enabled": false' in lines
    assert '"trust": "local"' in lines
    entry = read_registry(settings)["servers"]["mine"]
    assert entry["enabled"] is False
    assert entry["trust"] == "local"


def test_cli_missing_server_json_error_has_code(monkeypatch, settings, capsys):
    monkeypatch.setattr(registry, "load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["bethy-registry", "enable", "ghost", "--json"])
    with pytest.raises(SystemExit) as exit_info:
        registry.main()
    assert exit_info.value.code == 1
    assert json.loads(capsys.readouterr().err)["code"] == "not_found"
