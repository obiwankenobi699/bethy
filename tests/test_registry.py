"""Tests for the MCP registry (piece 12: B-15, B-31, B-32).

- list/export are pure reads and never write or sync (B-15);
- paths resolve from the repository root, not the caller's CWD;
- sync reconciles deletions, never overwrites entries it does not
  manage, and registers nothing when no Node runtime exists (B-32);
- export preserves every stored field, including requires_env (B-31);
- a corrupt registry recovers from the .bak copy or fails with an
  actionable RegistryError, never a raw JSON traceback (B-31);
- writes stay atomic (.tmp + chmod 0600 + replace) and keep a .bak.
"""

import json
import os
import shutil
import stat
import sys

import pytest

from bethy.config import Settings
from bethy.mcp import registry
from bethy.mcp.registry import (
    RegistryError,
    export_registry,
    read_registry,
    registry_path,
    sync_integrations,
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


@pytest.fixture()
def node_only(monkeypatch):
    """A PATH with node but no mise, regardless of the host."""
    real_which = shutil.which

    def fake_which(name, path=None):
        if name == "node":
            return "/usr/bin/node"
        if name == "mise":
            return None
        return real_which(name, path)

    monkeypatch.setattr(shutil, "which", fake_which)


@pytest.fixture()
def no_runtime(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)


def _integration(root, name):
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "mcp.mjs").write_text("// launcher\n")
    (folder / "mcp.json").write_text("{}\n")
    return folder


def _run_cli(monkeypatch, settings, argv):
    monkeypatch.setattr(registry, "load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["bethy-registry", *argv])
    registry.main()


# -- pure reads (B-15) ---------------------------------------------------


def test_list_does_not_create_or_modify_the_registry(
    monkeypatch, settings, tmp_path, capsys
):
    integrations = tmp_path / "integrations"
    _integration(integrations, "shop")
    monkeypatch.chdir(tmp_path)  # a CWD full of temptations
    _run_cli(monkeypatch, settings, ["list"])
    assert capsys.readouterr().out.strip() == "No MCP servers registered"
    assert not registry_path(settings).exists()


def test_export_does_not_sync(monkeypatch, settings, tmp_path, capsys):
    write_registry({"servers": {"manual": {"command": "/bin/true", "args": []}}}, settings)
    before = registry_path(settings).read_bytes()
    _run_cli(monkeypatch, settings, ["export"])
    exported = json.loads(capsys.readouterr().out)
    assert list(exported["mcpServers"]) == ["manual"]
    assert registry_path(settings).read_bytes() == before


def test_read_of_missing_registry_is_empty(settings):
    assert read_registry(settings) == {"servers": {}}


# -- sync: add, reconcile, protect, runtime (B-31/B-32) -------------------


def test_sync_registers_integrations(settings, tmp_path, node_only):
    root = tmp_path / "integrations"
    _integration(root, "shop")
    assert sync_integrations(root, settings) == ["shop"]
    entry = read_registry(settings)["servers"]["shop"]
    assert entry["command"] == "/usr/bin/node"
    assert entry["source"] == "pomerado"
    assert entry["transport"] == "stdio"


def test_sync_removes_entries_whose_integration_was_deleted(
    settings, tmp_path, node_only
):
    root = tmp_path / "integrations"
    _integration(root, "shop")
    _integration(root, "blog")
    assert sorted(sync_integrations(root, settings)) == ["blog", "shop"]
    shutil.rmtree(root / "shop")
    assert sync_integrations(root, settings) == ["blog"]
    assert sorted(read_registry(settings)["servers"]) == ["blog"]


def test_sync_with_a_missing_root_keeps_managed_entries(settings, tmp_path, node_only):
    root = tmp_path / "integrations"
    _integration(root, "shop")
    sync_integrations(root, settings)
    assert sync_integrations(tmp_path / "elsewhere", settings) == []
    assert "shop" in read_registry(settings)["servers"]


def test_sync_never_overwrites_a_manually_added_server(settings, tmp_path, node_only):
    write_registry(
        {"servers": {"shop": {"command": "/opt/manual", "args": [], "transport": "stdio"}}},
        settings,
    )
    root = tmp_path / "integrations"
    _integration(root, "shop")
    assert sync_integrations(root, settings) == []
    assert read_registry(settings)["servers"]["shop"]["command"] == "/opt/manual"


def test_sync_without_a_node_runtime_registers_nothing(
    settings, tmp_path, no_runtime
):
    root = tmp_path / "integrations"
    _integration(root, "shop")
    assert sync_integrations(root, settings) == []
    assert read_registry(settings)["servers"] == {}


def test_sync_ignores_folders_without_a_manifest(settings, tmp_path, node_only):
    root = tmp_path / "integrations"
    folder = root / "half"
    folder.mkdir(parents=True)
    (folder / "mcp.mjs").write_text("// no mcp.json\n")
    assert sync_integrations(root, settings) == []


# -- export shape (B-31) ---------------------------------------------------


def test_export_preserves_all_fields(settings):
    write_registry(
        {
            "servers": {
                "pomerado": {
                    "command": "/usr/bin/node",
                    "args": ["mint"],
                    "transport": "stdio",
                    "requires_env": ["OPENAI_API_KEY"],
                    "source": "/srv/pomerado",
                },
                "bethy": {
                    "command": "/venv/bin/python",
                    "args": ["-m", "bethy.mcp.server"],
                    "transport": "stdio",
                    "tools": ["list_sites", "check_attendance", "recall_memory"],
                },
            }
        },
        settings,
    )
    exported = export_registry(read_registry(settings))["mcpServers"]
    assert exported["pomerado"]["requires_env"] == ["OPENAI_API_KEY"]
    assert exported["pomerado"]["source"] == "/srv/pomerado"
    assert exported["pomerado"]["transport"] == "stdio"
    assert exported["bethy"]["tools"] == [
        "list_sites",
        "check_attendance",
        "recall_memory",
    ]


# -- corruption handling (B-31) --------------------------------------------


def test_corrupt_registry_recovers_from_the_backup(settings):
    write_registry({"servers": {"a": {"command": "/bin/true", "args": []}}}, settings)
    write_registry({"servers": {"b": {"command": "/bin/true", "args": []}}}, settings)
    # The second write backed up the first state; corrupt the live file.
    registry_path(settings).write_text("{not json")
    recovered = read_registry(settings)
    assert sorted(recovered["servers"]) == ["a"]
    # And the live file was repaired from the backup.
    assert sorted(read_registry(settings)["servers"]) == ["a"]


def test_corrupt_registry_without_a_backup_is_an_actionable_error(settings):
    registry_path(settings).write_text("{not json")
    with pytest.raises(RegistryError) as caught:
        read_registry(settings)
    message = str(caught.value)
    assert "not valid JSON" in message
    assert "bethy-registry sync" in message


def test_cli_reports_corruption_without_a_traceback(
    monkeypatch, settings, capsys
):
    registry_path(settings).write_text("{not json")
    with pytest.raises(SystemExit) as caught:
        _run_cli(monkeypatch, settings, ["list"])
    assert "error:" in str(caught.value.code)
    assert "Traceback" not in capsys.readouterr().err


# -- add/remove duplicates ---------------------------------------------------


def test_add_refuses_to_overwrite_an_existing_server(
    monkeypatch, settings, tmp_path
):
    executable = tmp_path / "tool"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)
    _run_cli(monkeypatch, settings, ["add", "mine", str(executable)])
    with pytest.raises(SystemExit):
        _run_cli(monkeypatch, settings, ["add", "mine", str(executable)])
    assert read_registry(settings)["servers"]["mine"]["command"] == str(
        executable.resolve()
    )


def test_remove_still_works(monkeypatch, settings, tmp_path):
    executable = tmp_path / "tool"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)
    _run_cli(monkeypatch, settings, ["add", "mine", str(executable)])
    _run_cli(monkeypatch, settings, ["remove", "mine"])
    assert read_registry(settings)["servers"] == {}


# -- write atomicity ---------------------------------------------------------


def test_write_is_atomic_and_private(settings):
    write_registry({"servers": {}}, settings)
    path = registry_path(settings)
    mode = stat.S_IMODE(os.stat(path).st_mode)
    assert mode == 0o600
    assert not path.with_suffix(".tmp").exists()


def test_add_accepts_hyphenated_names_and_refuses_case_clash(
    monkeypatch, settings, tmp_path
):
    executable = tmp_path / "tool"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)
    _run_cli(monkeypatch, settings, ["add", "my-tool", str(executable)])
    assert "my-tool" in read_registry(settings)["servers"]
    with pytest.raises(SystemExit, match="already registered"):
        _run_cli(monkeypatch, settings, ["add", "MY-TOOL", str(executable)])
    with pytest.raises(SystemExit, match="simple name"):
        _run_cli(monkeypatch, settings, ["add", "bad name!", str(executable)])
    with pytest.raises(SystemExit, match="cannot be removed"):
        _run_cli(monkeypatch, settings, ["remove", "bethy"])
