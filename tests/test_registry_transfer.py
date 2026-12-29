"""Tests for registry export/import safety.

Export hands launch commands to another client and import accepts a
launch catalog from a file: both directions are validated, neither
may smuggle trust, and file writes are atomic and private.
"""

import json
import stat
import sys

import pytest

from bethy.config import Settings
from bethy.mcp import registry
from bethy.mcp.registry import (
    RegistryError,
    export_registry,
    read_registry,
    write_export,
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


def _run_cli(monkeypatch, settings, argv):
    monkeypatch.setattr(registry, "load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["bethy-registry", *argv])
    registry.main()


def test_export_of_invalid_registry_is_actionable_not_keyerror():
    with pytest.raises(RegistryError, match="refusing to export"):
        export_registry({"servers": {"broken": {"args": []}}})


def test_export_is_sorted_and_detached_from_the_registry():
    registry_doc = {
        "servers": {
            "zeta": {"command": "/bin/true", "args": ["--x"]},
            "alpha": {"command": "/bin/true", "tools": ["recall"]},
        }
    }
    exported = export_registry(registry_doc)["mcpServers"]
    assert list(exported) == ["alpha", "zeta"]
    exported["zeta"]["args"].append("--evil")
    exported["alpha"]["tools"].append("evil")
    assert registry_doc["servers"]["zeta"]["args"] == ["--x"]
    assert registry_doc["servers"]["alpha"]["tools"] == ["recall"]


def test_write_export_is_private_and_refuses_overwrite(settings, tmp_path):
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    destination = tmp_path / "export.json"
    write_export(destination, read_registry(settings))
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    assert json.loads(destination.read_text())["mcpServers"]["a"]
    with pytest.raises(RegistryError, match="already exists"):
        write_export(destination, read_registry(settings))
    write_export(destination, read_registry(settings), force=True)


def test_write_export_refuses_symlink_destination(settings, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    link = tmp_path / "link.json"
    link.symlink_to(victim)
    with pytest.raises(RegistryError, match="symlink"):
        write_export(link, {"servers": {}}, force=True)
    assert victim.read_text() == "keep"


def test_cli_export_to_file(monkeypatch, settings, tmp_path, capsys):
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    destination = tmp_path / "out.json"
    _run_cli(monkeypatch, settings, ["export", "--output", str(destination)])
    assert "Exported 1 server(s)" in capsys.readouterr().out
    assert "a" in json.loads(destination.read_text())["mcpServers"]
    with pytest.raises(SystemExit):
        _run_cli(monkeypatch, settings, ["export", "--output", str(destination)])
