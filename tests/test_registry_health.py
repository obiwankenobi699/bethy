"""Tests for registry health/validate reporting.

Health is a pure read: it must describe ok, degraded, disabled, and
error catalogs without launching anything or raising tracebacks.
"""

import json
import sys

import pytest

from bethy.config import Settings
from bethy.mcp import registry
from bethy.mcp.health import registry_health, server_health, validate_registry_file
from bethy.mcp.registry import registry_path, write_registry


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


def test_empty_catalog_is_ok(settings):
    report = registry_health(settings)
    assert report["status"] == "ok"
    assert report["counts"]["total"] == 0
    assert report["registry_present"] is False


def test_healthy_server_reports_ok(settings):
    write_registry(
        {"servers": {"bethy": {"command": sys.executable, "args": ["-m", "bethy.mcp.server"]}}},
        settings,
    )
    report = registry_health(settings)
    assert report["status"] == "ok"
    server = report["servers"][0]
    assert server["status"] == "ok"
    assert server["trust"] == "builtin"  # legacy default for bethy
    assert server["command_executable"] is True


def test_missing_command_is_degraded_not_error(settings):
    write_registry(
        {"servers": {"ghost": {"command": "/no/such/program", "args": []}}}, settings
    )
    report = registry_health(settings)
    assert report["status"] == "degraded"
    assert report["servers"][0]["command_exists"] is False


def test_disabled_and_untrusted_are_visible(settings):
    write_registry(
        {
            "servers": {
                "off": {"command": "/bin/true", "args": [], "enabled": False},
                "sketchy": {"command": "/bin/true", "args": [], "trust": "untrusted"},
            }
        },
        settings,
    )
    report = registry_health(settings)
    by_name = {s["name"]: s["status"] for s in report["servers"]}
    assert by_name == {"off": "disabled", "sketchy": "degraded"}
    assert report["status"] == "degraded"


def test_invalid_entry_is_an_error_status():
    server = server_health("shop", {"command": "/bin/true", "transport": "http"})
    assert server["status"] == "error"
    assert server["issues"]


def test_unrecoverable_registry_reports_error_without_raising(settings):
    registry_path(settings).write_text("{corrupt")
    report = registry_health(settings)
    assert report["status"] == "error"
    assert "bethy-registry sync" in report["error"]


def test_validate_checks_the_live_file_without_recovering(settings):
    write_registry({"servers": {"a": {"command": "/bin/true", "args": []}}}, settings)
    write_registry({"servers": {"b": {"command": "/bin/true", "args": []}}}, settings)
    registry_path(settings).write_text("{corrupt")
    result = validate_registry_file(settings)
    assert result["valid"] is False
    # The live file is untouched: validate never repairs.
    assert registry_path(settings).read_text() == "{corrupt"


def test_cli_health_json(monkeypatch, settings, capsys):
    write_registry(
        {"servers": {"mine": {"command": "/bin/true", "args": []}}}, settings
    )
    _run_cli(monkeypatch, settings, ["health", "--json"])
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "ok"
    assert report["servers"][0]["name"] == "mine"


def test_cli_validate_exit_codes(monkeypatch, settings, capsys):
    _run_cli(monkeypatch, settings, ["validate"])  # absent = valid empty
    capsys.readouterr()
    registry_path(settings).write_text("{corrupt")
    with pytest.raises(SystemExit) as caught:
        _run_cli(monkeypatch, settings, ["validate", "--json"])
    assert caught.value.code == 1
    assert json.loads(capsys.readouterr().out)["valid"] is False


def test_export_makes_defaults_explicit(settings):
    from bethy.mcp.registry import export_registry

    exported = export_registry(
        {"servers": {"mine": {"command": "/bin/true", "args": []}}}
    )["mcpServers"]["mine"]
    assert exported["transport"] == "stdio"
    assert exported["enabled"] is True
    assert exported["trust"] == "local"


def test_cli_list_json_and_structured_error(monkeypatch, settings, capsys):
    write_registry(
        {"servers": {"mine": {"command": "/bin/true", "args": []}}}, settings
    )
    _run_cli(monkeypatch, settings, ["list", "--json"])
    assert json.loads(capsys.readouterr().out) == {
        "servers": ["mine"],
        "count": 1,
    }
    registry_path(settings).write_text("{corrupt")
    with pytest.raises(SystemExit) as caught:
        _run_cli(monkeypatch, settings, ["list", "--json"])
    assert caught.value.code == 1
    assert "error" in json.loads(capsys.readouterr().err)


def test_health_reports_recovery_and_backup_validity(settings):
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    registry_path(settings).write_text("{corrupt")
    report = registry_health(settings)
    assert report["recovered_from_backup"] is True
    assert report["live_file_valid"] is False
    assert report["backup_valid"] is True
    assert report["registry_present"] is True  # restored by recovery
    assert report["servers"][0]["name"] == "a"


def test_health_reports_missing_env_names_only(settings, monkeypatch):
    monkeypatch.delenv("BETHY_TEST_MISSING_KEY", raising=False)
    write_registry(
        {
            "servers": {
                "needy": {
                    "command": "/bin/true",
                    "requires_env": ["BETHY_TEST_MISSING_KEY"],
                }
            }
        },
        settings,
    )
    report = registry_health(settings)
    server = report["servers"][0]
    assert server["missing_env"] == ["BETHY_TEST_MISSING_KEY"]
    assert server["status"] == "degraded"
    assert report["status"] == "degraded"
    monkeypatch.setenv("BETHY_TEST_MISSING_KEY", "present-but-never-reported")
    report = registry_health(settings)
    assert report["servers"][0]["missing_env"] == []
    assert report["servers"][0]["status"] == "ok"
    assert "present-but-never-reported" not in json.dumps(report)
