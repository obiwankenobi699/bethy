"""Tests for the localhost dashboard API (bethy/ui_api.py).

The contract under test: loopback Host only, read-only routes, no
filesystem paths or launch arguments in any payload, and registry
problems reported as structured dashboard states instead of 500s.
"""

import json

import pytest
from fastapi.testclient import TestClient

from bethy.config import Settings
from bethy.mcp.registry import registry_path, write_registry
from bethy.ui_api import _bind_address, create_app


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
    write_registry(
        {
            "servers": {
                "mine": {
                    "command": "/bin/true",
                    "args": ["--root", "/private/path"],
                    "requires_env": ["OPENAI_API_KEY"],
                    "tools": ["recall_memory"],
                },
                "off": {"command": "/bin/true", "args": [], "enabled": False},
            }
        },
        settings,
    )
    return TestClient(create_app(settings), base_url="http://127.0.0.1:8765")


def test_health_reports_registry_status(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "bethy-ui-api"
    assert body["counts"]["total"] == 2
    assert response.headers["cache-control"] == "no-store"


def test_registry_overview_scrubs_paths_and_args(client, settings):
    response = client.get("/api/registry")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["count"] == 2
    dumped = json.dumps(body)
    assert "/private/path" not in dumped
    assert str(settings.data_dir) not in dumped
    assert "registry_path" not in body["health"]
    assert "path" not in body["validation"]
    # requires_env stays names-only.
    mine = next(s for s in body["servers"] if s["name"] == "mine")
    assert mine["requires_env"] == ["OPENAI_API_KEY"]


def test_registry_filters_and_bad_filter(client):
    assert client.get("/api/registry", params={"enabled": "false"}).json()[
        "count"
    ] == 1
    assert client.get("/api/registry", params={"q": "recall"}).json()[
        "count"
    ] == 1
    bad = client.get("/api/registry", params={"trust": "kinda"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_request"


def test_server_detail_and_not_found(client):
    ok = client.get("/api/registry/mine")
    assert ok.status_code == 200
    assert ok.json()["server"]["tools"] == ["recall_memory"]
    missing = client.get("/api/registry/nope")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_non_loopback_host_is_refused(client):
    response = client.get(
        "/api/registry", headers={"host": "evil.example.com"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden_host"
    # Loopback spellings still work.
    assert (
        client.get("/api/health", headers={"host": "localhost:8765"}).status_code
        == 200
    )
    assert (
        client.get("/api/health", headers={"host": "[::1]:8765"}).status_code
        == 200
    )


def test_api_is_read_only(client):
    assert client.post("/api/registry", json={}).status_code == 405
    assert client.delete("/api/registry/mine").status_code == 405


def test_corrupt_registry_is_a_state_not_a_500(client, settings):
    registry_path(settings).write_text("{corrupt")
    backup = registry_path(settings).with_name("mcp_registry.json.bak")
    backup.write_text("{also corrupt")
    response = client.get("/api/registry")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "registry_error"
    assert body["servers"] == []
    assert body["health"]["status"] == "error"


def test_bind_address_refuses_public_hosts(monkeypatch):
    monkeypatch.setenv("BETHY_UI_API_HOST", "0.0.0.0")
    with pytest.raises(ValueError, match="loopback"):
        _bind_address()
    monkeypatch.setenv("BETHY_UI_API_HOST", "192.168.1.10")
    with pytest.raises(ValueError, match="loopback"):
        _bind_address()
    monkeypatch.delenv("BETHY_UI_API_HOST")
    monkeypatch.setenv("BETHY_UI_API_PORT", "not-a-port")
    with pytest.raises(ValueError, match="number"):
        _bind_address()
    monkeypatch.setenv("BETHY_UI_API_PORT", "8765")
    assert _bind_address() == ("127.0.0.1", 8765)


def test_memory_endpoint_search_and_validation(client, settings):
    from bethy.store import Store

    store = Store(settings.data_dir)
    store.remember("passport in the blue folder")
    store.remember("gym renews in March")
    body = client.get("/api/memory", params={"q": "blue"}).json()
    assert body["ok"] is True
    assert body["total"] == 2
    assert [m["note"] for m in body["memories"]] == [
        "passport in the blue folder"
    ]
    assert client.get("/api/memory").json()["count"] == 2
    too_long = client.get("/api/memory", params={"q": "q" * 201})
    assert too_long.status_code == 400
    assert too_long.json()["error"]["code"] == "invalid_request"


def test_memory_endpoint_missing_database(client, settings):
    # The registry fixture writes only the registry; no database yet.
    response = client.get("/api/memory")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["database_present"] is False
    assert body["memories"] == []
    assert not (settings.data_dir / "bethy.sqlite3").exists()


def test_system_endpoint_shape_and_no_paths(client, settings):
    response = client.get("/api/system")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["sites"]["configured"] is False
    assert body["bridge"]["configured"] is False
    assert body["whatsapp_cloud"]["configured"] is False
    assert str(settings.data_dir) not in json.dumps(body)


def test_new_endpoints_keep_host_guard_and_read_only(client):
    for path in ("/api/memory", "/api/system"):
        refused = client.get(path, headers={"host": "evil.example.com"})
        assert refused.status_code == 403
        assert client.post(path, json={}).status_code == 405


def test_forbidden_host_response_carries_security_headers(client):
    response = client.get(
        "/api/registry", headers={"host": "evil.example.com"}
    )
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_unknown_route_and_wrong_method_are_structured(client):
    missing = client.get("/api/nope")
    assert missing.status_code == 404
    assert missing.json()["ok"] is False
    assert missing.json()["error"]["code"] == "not_found"
    wrong = client.post("/api/registry", json={})
    assert wrong.status_code == 405
    assert wrong.json()["error"]["code"] == "method_not_allowed"
    assert "detail" not in wrong.json()


def test_oversized_registry_filters_are_rejected(client):
    for param in ("q", "trust", "tool", "requires_env"):
        response = client.get("/api/registry", params={param: "x" * 129})
        assert response.status_code == 400, param
        body = response.json()
        assert body["error"]["code"] == "invalid_request"
        assert body["servers"] == []
        # The rejected value is never echoed back.
        assert "x" * 129 not in response.text
    # At the bound is still a normal search.
    assert client.get("/api/registry", params={"q": "x" * 128}).status_code == 200
