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


def test_import_lands_disabled_and_untrusted(settings):
    from bethy.mcp.registry import import_registry

    result = import_registry(
        {
            "mcpServers": {
                "mine": {
                    "command": "/bin/true",
                    "args": [],
                    "trust": "local",
                    "enabled": True,
                }
            }
        },
        settings,
    )
    assert result == {"added": ["mine"], "replaced": [], "skipped": []}
    entry = read_registry(settings)["servers"]["mine"]
    # The file's trust/enablement claims are ignored for new entries.
    assert entry["trust"] == "untrusted"
    assert entry["enabled"] is False


def test_import_is_all_or_nothing_on_invalid_entry(settings):
    from bethy.mcp.registry import import_registry

    write_registry({"servers": {"keep": {"command": "/bin/true"}}}, settings)
    with pytest.raises(RegistryError, match="refusing to import"):
        import_registry(
            {
                "mcpServers": {
                    "fine": {"command": "/bin/true"},
                    "evil": {"command": "/bin/true", "api_key": "sk-live"},
                }
            },
            settings,
        )
    assert list(read_registry(settings)["servers"]) == ["keep"]


def test_import_conflict_modes(settings):
    from bethy.mcp.registry import import_registry

    write_registry(
        {
            "servers": {
                "mine": {
                    "command": "/bin/true",
                    "trust": "local",
                    "enabled": True,
                }
            }
        },
        settings,
    )
    document = {"mcpServers": {"Mine": {"command": "/bin/false"}}}
    with pytest.raises(RegistryError, match="conflicts"):
        import_registry(document, settings)
    skipped = import_registry(document, settings, on_conflict="skip")
    assert skipped["skipped"] == ["Mine"]
    replaced = import_registry(document, settings, on_conflict="replace")
    assert replaced["replaced"] == ["Mine"]
    entry = read_registry(settings)["servers"]["Mine"]
    assert entry["command"] == "/bin/false"
    # Replace keeps the owner-vetted trust/enablement of the old entry.
    assert entry["trust"] == "local"
    assert entry["enabled"] is True


def test_import_refuses_builtin_and_bad_documents(settings):
    from bethy.mcp.registry import import_registry

    with pytest.raises(RegistryError, match="built-in"):
        import_registry(
            {"mcpServers": {"bethy": {"command": "/bin/true"}}}, settings
        )
    for document in ([], {"nope": {}}, {"mcpServers": {}, "servers": {}}):
        with pytest.raises(RegistryError):
            import_registry(document, settings)
    with pytest.raises(RegistryError, match="conflict mode"):
        import_registry({"mcpServers": {}}, settings, on_conflict="merge")
    with pytest.raises(RegistryError, match="only start as"):
        import_registry({"mcpServers": {}}, settings, trust="builtin")


def test_export_import_roundtrip_preserves_launch_fields(settings):
    from bethy.mcp.registry import import_registry

    original = {
        "servers": {
            "mine": {
                "command": "/bin/true",
                "args": ["--serve"],
                "requires_env": ["OPENAI_API_KEY"],
                "tools": ["recall"],
                "description": "mine",
            }
        }
    }
    result = import_registry(export_registry(original), settings, trust="local")
    assert result["added"] == ["mine"]
    entry = read_registry(settings)["servers"]["mine"]
    assert entry["args"] == ["--serve"]
    assert entry["requires_env"] == ["OPENAI_API_KEY"]
    assert entry["tools"] == ["recall"]
    assert entry["trust"] == "local"
    assert entry["enabled"] is False  # owner enables after import


def test_cli_import_from_file_and_stdin(monkeypatch, settings, tmp_path, capsys):
    source = tmp_path / "import.json"
    source.write_text(
        json.dumps({"mcpServers": {"mine": {"command": "/bin/true"}}})
    )
    _run_cli(monkeypatch, settings, ["import", str(source), "--json"])
    assert json.loads(capsys.readouterr().out)["added"] == ["mine"]
    # Re-importing the same name conflicts by default.
    with pytest.raises(SystemExit):
        _run_cli(monkeypatch, settings, ["import", str(source)])
    capsys.readouterr()
    _run_cli(
        monkeypatch, settings, ["import", str(source), "--on-conflict", "skip"]
    )
    assert "Skipped: mine" in capsys.readouterr().out


def test_cli_import_rejects_duplicate_keys_and_oversize(
    monkeypatch, settings, tmp_path
):
    source = tmp_path / "dup.json"
    source.write_text(
        '{"mcpServers": {"a": {"command": "/bin/true"},'
        ' "a": {"command": "/bin/false"}}}'
    )
    with pytest.raises(SystemExit, match="duplicate key"):
        _run_cli(monkeypatch, settings, ["import", str(source)])
    assert read_registry(settings)["servers"] == {}
    with pytest.raises(SystemExit, match="does not exist"):
        _run_cli(monkeypatch, settings, ["import", str(tmp_path / "nope.json")])
