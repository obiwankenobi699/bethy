"""Tests for the structured registry API and doctor hints."""

import json
import sys

import pytest

from bethy.config import Settings
from bethy.mcp import registry
from bethy.mcp.api import (
    registry_overview,
    server_detail,
    update_enabled,
    update_trust,
)
from bethy.mcp.health import doctor_hints, registry_health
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


@pytest.fixture(autouse=True)
def catalog(settings):
    write_registry(
        {
            "servers": {
                "mine": {
                    "command": "/bin/true",
                    "args": ["--root", "/private/path"],
                    "requires_env": ["OPENAI_API_KEY"],
                },
                "ghost": {"command": "/no/such/program", "args": []},
                "off": {"command": "/bin/true", "args": [], "enabled": False},
            }
        },
        settings,
    )


def test_overview_combines_health_validation_and_summaries(settings):
    overview = registry_overview(settings)
    assert overview["ok"] is True
    assert overview["count"] == 3
    assert overview["validation"]["valid"] is True
    assert overview["health"]["status"] == "degraded"
    assert "/private/path" not in json.dumps(overview)


def test_overview_filters_and_bad_filter(settings):
    assert registry_overview(settings, enabled=False)["count"] == 1
    bad = registry_overview(settings, trust="kinda")
    assert bad["ok"] is False
    assert bad["error"]["code"] == "invalid_request"


def test_detail_and_updates_return_structured_results(settings):
    assert server_detail("mine", settings)["server"]["name"] == "mine"
    missing = server_detail("nope", settings)
    assert missing == {
        "ok": False,
        "error": {"code": "not_found", "message": "server 'nope' is not registered"},
    }
    assert update_enabled("mine", False, settings)["changed"] is True
    assert update_trust("mine", "builtin", settings)["ok"] is False


def test_overview_on_corrupt_registry_is_structured(settings):
    registry_path(settings).write_text("{corrupt")
    overview = registry_overview(settings)
    assert overview["ok"] is False
    assert overview["servers"] == []
    assert overview["validation"]["valid"] is False


def test_doctor_hints_are_actionable(settings):
    hints = doctor_hints(registry_health(settings))
    joined = "\n".join(hints)
    assert "ghost: command /no/such/program does not exist" in joined
    assert "bethy-registry enable off" in joined
    assert "OPENAI_API_KEY" in joined
    assert "/private/path" not in joined


def test_cli_doctor_json(monkeypatch, settings, capsys):
    monkeypatch.setattr(registry, "load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["bethy-registry", "doctor", "--json"])
    registry.main()  # degraded is reported, not an exit failure
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "degraded"
    assert report["hints"]
