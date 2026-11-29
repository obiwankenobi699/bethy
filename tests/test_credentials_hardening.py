"""Credential hardening tests (piece 8, B-12/B-29).

Before the fix, a rotated or malformed BETHY_SECRET_KEY and a corrupted
stored login crashed the request with a raw cryptography error, and the
CLI happily saved empty usernames and logins for sites that do not
exist. These tests pin the typed, actionable, secret-free failures.
"""

import json
import sys

import pytest
from cryptography.fernet import Fernet

from bethy import credentials
from bethy.config import Settings
from bethy.credentials import CredentialError, cipher, get_login
from bethy.store import Store


def _settings(tmp_path, secret_key: str) -> Settings:
    return Settings(
        allowed_number="",
        app_secret="",
        verify_token="",
        access_token="",
        phone_number_id="",
        api_version="v24.0",
        secret_key=secret_key,
        data_dir=tmp_path / "data",
        sites_file=tmp_path / "sites.json",
        bridge_db=tmp_path / "bridge.db",
        bridge_url="http://127.0.0.1:8080",
    )


def test_missing_key_raises_typed_actionable_error(tmp_path):
    with pytest.raises(CredentialError, match="BETHY_SECRET_KEY"):
        cipher(_settings(tmp_path, ""))


def test_malformed_key_raises_typed_error_without_leaking_the_key(tmp_path):
    bad_key = "not-a-real-fernet-key"
    with pytest.raises(CredentialError) as caught:
        cipher(_settings(tmp_path, bad_key))
    message = str(caught.value)
    assert "new-key" in message
    assert bad_key not in message


def test_credential_error_is_a_value_error_for_backwards_compatibility():
    assert issubclass(CredentialError, ValueError)


def test_wrong_key_get_login_reports_resave_not_a_traceback(tmp_path, store: Store):
    saved_with = _settings(tmp_path, Fernet.generate_key().decode())
    encryption = cipher(saved_with)
    store.save_credentials(
        "college",
        encryption.encrypt(b"mukul"),
        encryption.encrypt(b"s3cret-value"),
    )
    current = _settings(tmp_path, Fernet.generate_key().decode())
    with pytest.raises(CredentialError) as caught:
        get_login(store, "college", current)
    message = str(caught.value)
    assert "bethy-credentials set college" in message
    assert "s3cret-value" not in message
    assert "mukul" not in message


def test_corrupted_stored_login_reports_resave(tmp_path, store: Store):
    store.save_credentials("college", b"not-encrypted", b"also-not-encrypted")
    settings = _settings(tmp_path, Fernet.generate_key().decode())
    with pytest.raises(CredentialError, match="could not be decrypted"):
        get_login(store, "college", settings)


def test_valid_key_still_decrypts_existing_logins(tmp_path, store: Store):
    # Stored format stays Fernet-compatible: a login saved before the
    # hardening must keep working with the same key.
    settings = _settings(tmp_path, Fernet.generate_key().decode())
    encryption = cipher(settings)
    store.save_credentials(
        "college", encryption.encrypt(b"user"), encryption.encrypt(b"pass")
    )
    assert get_login(store, "college", settings) == ("user", "pass")


def _run_cli_set(monkeypatch, tmp_path, site, username, password, sites=None):
    monkeypatch.setenv("BETHY_SECRET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("BETHY_DATA_DIR", str(tmp_path / "data"))
    sites_file = tmp_path / "sites.json"
    sites_file.write_text(json.dumps(sites or {}))
    monkeypatch.setenv("BETHY_SITES_FILE", str(sites_file))
    monkeypatch.setattr(sys, "argv", ["bethy-credentials", "set", site])
    monkeypatch.setattr("builtins.input", lambda prompt="": username)
    monkeypatch.setattr(credentials.getpass, "getpass", lambda prompt="": password)
    credentials.main()
    return Store(tmp_path / "data")


_PROFILE = {
    "login_url": "https://portal.example.edu/login",
    "username_selector": "#username",
    "password_selector": "#password",
    "submit_selector": "#submit",
    "attendance_url": "https://portal.example.edu/attendance",
    "attendance_selector": ".attendance",
}


def test_cli_rejects_an_empty_username(monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        _run_cli_set(
            monkeypatch, tmp_path, "college", "", "pw",
            sites={"college": _PROFILE},
        )


def test_cli_rejects_an_empty_password(monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        _run_cli_set(
            monkeypatch, tmp_path, "college", "mukul", "",
            sites={"college": _PROFILE},
        )


def test_cli_warns_for_a_site_with_no_profile_but_still_saves(
    monkeypatch, tmp_path, capsys
):
    store = _run_cli_set(
        monkeypatch, tmp_path, "hogwarts", "mukul", "pw",
        sites={"college": _PROFILE},
    )
    assert "no site profile named 'hogwarts'" in capsys.readouterr().err
    assert get_login(store, "hogwarts") == ("mukul", "pw")


def test_cli_does_not_warn_for_a_known_site(monkeypatch, tmp_path, capsys):
    store = _run_cli_set(
        monkeypatch, tmp_path, "college", "mukul", "pw",
        sites={"college": _PROFILE},
    )
    assert "no site profile" not in capsys.readouterr().err
    assert get_login(store, "college") == ("mukul", "pw")


def test_dispatch_surfaces_the_credential_error_message(monkeypatch, store: Store):
    # The WhatsApp path must show the owner the actionable re-save
    # message, not fall through to the transports' generic failure.
    import asyncio

    from bethy import dispatch

    class FakePolicyClient:
        async def route(self, text, sites):
            return {"action": "attendance.check", "argument": "college", "decision": "ALLOW"}

    def broken_get_login(store_, name):
        raise CredentialError("The saved login for college could not be decrypted.")

    monkeypatch.setattr(dispatch, "policy_client", FakePolicyClient())
    monkeypatch.setattr(dispatch, "get_login", broken_get_login)
    reply = asyncio.run(
        dispatch.handle("check attendance college", {"college": object()}, store)
    )
    assert reply == "The saved login for college could not be decrypted."
