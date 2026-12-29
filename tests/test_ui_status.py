"""Tests for dashboard memory/system payloads (bethy/ui_status.py).

The contract: memory recall is a pure read that creates nothing,
system status carries booleans and site names only, and no path,
URL, phone number, or credential value appears in either payload.
"""

import json
from dataclasses import replace

import pytest

from bethy.config import Settings
from bethy.store import Store
from bethy.ui_status import MAX_NOTE_CHARS, memory_overview, system_overview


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
        data_dir=tmp_path / "data",
        sites_file=tmp_path / "sites.json",
        bridge_db=tmp_path / "bridge.db",
        bridge_url="http://127.0.0.1:8080",
    )


def test_memory_overview_missing_database_creates_nothing(settings):
    body = memory_overview(settings)
    assert body["ok"] is True
    assert body["database_present"] is False
    assert body["total"] == 0
    assert body["memories"] == []
    # Viewing the dashboard must not create the data dir or database.
    assert not settings.data_dir.exists()


def test_memory_overview_recall_semantics(settings):
    store = Store(settings.data_dir)
    store.remember("passport is in the blue folder")
    store.remember("Blue folder also has the visa letter")
    store.remember("gym renews in March")
    body = memory_overview(settings, "blue folder")
    assert body["ok"] is True
    assert body["total"] == 3
    assert body["count"] == 2
    # Newest first, every term must match.
    assert body["memories"][0]["note"].startswith("Blue folder")
    assert memory_overview(settings, "blue march")["count"] == 0
    assert memory_overview(settings)["count"] == 3


def test_memory_overview_terms_are_literal(settings):
    store = Store(settings.data_dir)
    store.remember("scored 86% in attendance")
    store.remember("scored 860 points")
    body = memory_overview(settings, "86%")
    assert [m["note"] for m in body["memories"]] == [
        "scored 86% in attendance"
    ]


def test_memory_overview_truncates_long_notes(settings):
    Store(settings.data_dir).remember("x" * (MAX_NOTE_CHARS + 50))
    body = memory_overview(settings)
    assert len(body["memories"][0]["note"]) == MAX_NOTE_CHARS
    assert body["memories"][0]["truncated"] is True


def test_memory_overview_rejects_overlong_query(settings):
    body = memory_overview(settings, "q" * 201)
    assert body["ok"] is False
    assert body["error"]["code"] == "invalid_request"
    assert body["memories"] == []


def test_memory_overview_corrupt_database_is_a_state(settings):
    settings.data_dir.mkdir(parents=True)
    (settings.data_dir / "bethy.sqlite3").write_bytes(b"not sqlite at all")
    body = memory_overview(settings)
    assert body["ok"] is False
    assert body["error"]["code"] == "memory_unavailable"
    assert body["database_present"] is True


def test_system_overview_unconfigured(settings):
    body = system_overview(settings)
    assert body["ok"] is True
    assert body["sites"] == {
        "configured": False,
        "valid": True,
        "count": 0,
        "names": [],
        "error": None,
    }
    assert body["bridge"]["configured"] is False
    assert body["whatsapp_cloud"]["configured"] is False
    assert body["storage"]["database_present"] is False
    assert set(body["router"]) == {
        "policy_present",
        "binary_present",
        "binary_executable",
    }
    assert all(isinstance(v, bool) for v in body["router"].values())


def test_system_overview_sites_names_only(settings):
    settings.sites_file.write_text(
        json.dumps(
            {
                "college": {
                    "login_url": "https://portal.example.edu/login",
                    "username_selector": "#u",
                    "password_selector": "#p",
                    "submit_selector": "#s",
                    "attendance_url": "https://portal.example.edu/att",
                    "attendance_selector": ".att",
                }
            }
        )
    )
    body = system_overview(settings)
    assert body["sites"]["names"] == ["college"]
    assert body["sites"]["valid"] is True
    dumped = json.dumps(body)
    assert "portal.example.edu" not in dumped
    assert str(settings.sites_file) not in dumped


def test_system_overview_invalid_sites_file(settings):
    settings.sites_file.write_text("{not json, secret-ish contents")
    body = system_overview(settings)
    assert body["sites"]["configured"] is True
    assert body["sites"]["valid"] is False
    assert body["sites"]["names"] == []
    assert "secret-ish" not in json.dumps(body)


def test_system_overview_configured_without_leaking_values(settings, tmp_path):
    settings.bridge_db.write_bytes(b"bridge")
    configured = replace(
        settings,
        allowed_number="919999999999",
        app_secret="dummy-app-value",
        verify_token="dummy-verify-value",
        access_token="dummy-access-value",
        phone_number_id="1234567890",
    )
    body = system_overview(configured)
    assert body["bridge"]["configured"] is True
    assert body["whatsapp_cloud"]["configured"] is True
    dumped = json.dumps(body)
    for value in (
        "919999999999",
        "dummy-app-value",
        "dummy-verify-value",
        "dummy-access-value",
        "1234567890",
        "127.0.0.1:8080",
        str(tmp_path),
    ):
        assert value not in dumped


def test_system_overview_non_loopback_bridge_url(settings):
    settings.bridge_db.write_bytes(b"bridge")
    body = system_overview(
        replace(
            settings,
            allowed_number="919999999999",
            bridge_url="http://192.168.1.10:8080",
        )
    )
    assert body["bridge"]["url_loopback"] is False
    assert body["bridge"]["configured"] is False
    assert "192.168.1.10" not in json.dumps(body)
