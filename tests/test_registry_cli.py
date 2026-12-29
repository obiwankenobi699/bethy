"""CLI tests for registry list filters and the show command."""

import json
import sys

import pytest

from bethy.config import Settings
from bethy.mcp import registry
from bethy.mcp.registry import write_registry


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
                "bethy": {
                    "command": sys.executable,
                    "args": ["-m", "bethy.mcp.server"],
                    "tools": ["recall_memory"],
                },
                "off": {
                    "command": "/bin/true",
                    "args": ["--root", "/private/path"],
                    "enabled": False,
                    "trust": "untrusted",
                },
            }
        },
        settings,
    )


def run_cli(monkeypatch, settings, argv):
    monkeypatch.setattr(registry, "load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["bethy-registry", *argv])
    registry.main()


def test_list_filters(monkeypatch, settings, capsys):
    run_cli(monkeypatch, settings, ["list", "--disabled"])
    assert capsys.readouterr().out.strip() == "off"
    run_cli(monkeypatch, settings, ["list", "--search", "recall"])
    assert capsys.readouterr().out.strip() == "bethy"
    run_cli(monkeypatch, settings, ["list", "--trust", "untrusted", "--json"])
    assert json.loads(capsys.readouterr().out) == {"servers": ["off"], "count": 1}
    run_cli(monkeypatch, settings, ["list", "--search", "ghost"])
    assert capsys.readouterr().out.strip() == "No MCP servers match"


def test_list_details_json_withholds_args(monkeypatch, settings, capsys):
    run_cli(monkeypatch, settings, ["list", "--details", "--json"])
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["count"] == 2
    assert "/private/path" not in out
    assert all("args" not in server for server in payload["servers"])


def test_show_human_and_json(monkeypatch, settings, capsys):
    run_cli(monkeypatch, settings, ["show", "off"])
    out = capsys.readouterr().out
    assert "off: disabled" in out
    assert "trust=untrusted" in out
    assert "/private/path" not in out
    run_cli(monkeypatch, settings, ["show", "off", "--json", "--full"])
    summary = json.loads(capsys.readouterr().out)
    assert summary["args"] == ["--root", "/private/path"]


def test_show_missing_server_structured_error(monkeypatch, settings, capsys):
    with pytest.raises(SystemExit) as exit_info:
        run_cli(monkeypatch, settings, ["show", "ghost", "--json"])
    assert exit_info.value.code == 1
    error = json.loads(capsys.readouterr().err)
    assert error["code"] == "not_found"
    assert "ghost" in error["error"]
