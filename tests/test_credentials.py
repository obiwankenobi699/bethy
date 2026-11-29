"""Characterisation tests for encrypted credential storage.

Covers the round trip used by bethy/credentials.py: logins are encrypted
with the Fernet key from the environment before they reach SQLite, and
get_login decrypts them back. The raw bytes in the DB must not be the
plaintext.
"""

from bethy.credentials import cipher, get_login
from bethy.db import Store


def test_credential_round_trip(store: Store):
    encryption = cipher()
    store.save_credentials(
        "college",
        encryption.encrypt(b"mukul"),
        encryption.encrypt(b"s3cret"),
    )
    assert get_login(store, "college") == ("mukul", "s3cret")


def test_stored_credentials_are_not_plaintext(store: Store):
    encryption = cipher()
    store.save_credentials(
        "college",
        encryption.encrypt(b"mukul"),
        encryption.encrypt(b"s3cret"),
    )
    row = store.get_credentials("college")
    assert row is not None
    assert b"s3cret" not in row[1]
    assert b"mukul" not in row[0]


def test_get_login_for_unknown_site_returns_none(store: Store):
    assert get_login(store, "nowhere") is None


def test_save_credentials_overwrites_existing_site(store: Store):
    encryption = cipher()
    store.save_credentials("college", encryption.encrypt(b"old"), encryption.encrypt(b"pw1"))
    store.save_credentials("college", encryption.encrypt(b"new"), encryption.encrypt(b"pw2"))
    assert get_login(store, "college") == ("new", "pw2")
