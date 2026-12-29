"""End-to-end regression tests across the sprint's moving parts.

Unit tests cover the registry, the UI API, and the payload builders
in isolation. These tests pin the seams between them: a registry
lifecycle (import -> disabled -> owner enables -> corrupt file ->
last-known-good recovery) must be visible through the dashboard API
exactly as the CLI left it, and every dashboard payload together
must stay free of paths, launch arguments, and secret values.
"""

import json

import pytest
from fastapi.testclient import TestClient

from bethy.config import Settings
from bethy.mcp.api import update_enabled, update_trust
from bethy.mcp.registry import import_registry, registry_path, write_registry
from bethy.store import Store
from bethy.ui_api import create_app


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
def client(settings):
    return TestClient(create_app(settings), base_url="http://127.0.0.1:8765")


def _servers(client):
    body = client.get("/api/registry").json()
    return {server["name"]: server for server in body["servers"]}


def test_imported_server_is_disabled_until_owner_enables_it(client, settings):
    import_registry(
        {
            "mcpServers": {
                "imported": {
                    "command": "/bin/true",
                    "args": ["--root", "/private/path"],
                    # Claims inside the file grant nothing.
                    "enabled": True,
                    "trust": "local",
                }
            }
        },
        settings,
    )
    server = _servers(client)["imported"]
    assert server["enabled"] is False
    assert server["trust"] == "untrusted"

    # The owner's explicit promotion (the CLI-validated path) is what
    # the dashboard then reports — no dashboard mutation route exists.
    assert update_trust("imported", "local", settings)["ok"] is True
    assert update_enabled("imported", True, settings)["ok"] is True
    server = _servers(client)["imported"]
    assert server["enabled"] is True
    assert server["trust"] == "local"
    assert client.post("/api/registry/imported", json={}).status_code == 405


def test_corrupt_registry_recovers_and_dashboard_says_so(client, settings):
    write_registry(
        {"servers": {"mine": {"command": "/bin/true", "args": []}}},
        settings,
    )
    # A second write leaves the first good state as the .bak copy.
    write_registry(
        {
            "servers": {
                "mine": {"command": "/bin/true", "args": []},
                "other": {"command": "/bin/true", "args": []},
            }
        },
        settings,
    )
    registry_path(settings).write_text("{corrupt")

    body = client.get("/api/registry").json()
    assert body["ok"] is True
    assert body["health"]["recovered_from_backup"] is True
    assert body["health"]["live_file_valid"] is False
    assert body["health"]["backup_valid"] is True
    # The recovered (last-known-good) catalog is what is shown.
    assert [s["name"] for s in body["servers"]] == ["mine"]
    health = client.get("/api/health").json()
    assert health["counts"]["total"] == 1


def test_legacy_registry_loads_with_explicit_defaults(client, settings):
    # Pre-sprint entries have no enabled/trust/transport metadata.
    registry_path(settings).parent.mkdir(parents=True, exist_ok=True)
    registry_path(settings).write_text(
        json.dumps(
            {"servers": {"legacy": {"command": "/bin/true", "args": []}}}
        )
    )
    server = _servers(client)["legacy"]
    assert server["enabled"] is True
    assert server["trust"] == "local"
    assert server["transport"] == "stdio"


def test_all_dashboard_payloads_together_leak_nothing(client, settings):
    write_registry(
        {
            "servers": {
                "mine": {
                    "command": "/bin/true",
                    "args": ["--root", "/private/path"],
                    "requires_env": ["OPENAI_API_KEY"],
                }
            }
        },
        settings,
    )
    store = Store(settings.data_dir)
    store.remember("passport in the blue folder")
    settings.sites_file.write_text(
        json.dumps(
            {
                "college": {
                    "login_url": "https://portal.example.edu/login",
                    "username_selector": "#u",
                    "password_selector": "#p",
                    "submit_selector": "#go",
                    "attendance_url": "https://portal.example.edu/att",
                    "attendance_selector": "#att",
                }
            }
        )
    )

    payloads = [
        client.get(path).json()
        for path in (
            "/api/health",
            "/api/registry",
            "/api/registry/mine",
            "/api/memory",
            "/api/system",
        )
    ]
    dumped = json.dumps(payloads)
    assert "/private/path" not in dumped
    assert "portal.example.edu" not in dumped
    assert str(settings.data_dir) not in dumped
    assert "OPENAI_API_KEY" in dumped  # names only, by design
    # And the useful content is actually there.
    assert payloads[3]["memories"][0]["note"] == "passport in the blue folder"
    assert payloads[4]["sites"]["names"] == ["college"]
