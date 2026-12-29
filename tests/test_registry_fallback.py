"""Last-known-good fallback tests for the MCP registry.

Recovery contract: a corrupt, schema-invalid, oversized, or missing
registry recovers from the ``.bak`` copy; writing never overwrites a
good backup with a corrupt current file; when nothing is recoverable
the error is actionable, never a traceback.
"""

import json
import os
import stat

import pytest

from bethy.config import Settings
from bethy.mcp.registry import (
    RegistryError,
    read_registry,
    registry_path,
    write_registry,
)
from bethy.mcp.validation import MAX_REGISTRY_BYTES

A = {"servers": {"a": {"command": "/bin/true", "args": []}}}
B = {"servers": {"b": {"command": "/bin/true", "args": []}}}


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


def _backup(settings):
    path = registry_path(settings)
    return path.with_name(path.name + ".bak")


def test_missing_registry_recovers_from_backup(settings):
    write_registry(A, settings)
    write_registry(B, settings)  # backup now holds A
    registry_path(settings).unlink()
    assert sorted(read_registry(settings)["servers"]) == ["a"]
    # The live file was restored, privately.
    assert registry_path(settings).is_file()
    assert stat.S_IMODE(os.stat(registry_path(settings)).st_mode) == 0o600


def test_missing_registry_without_backup_is_empty(settings):
    assert read_registry(settings) == {"servers": {}}
    assert not registry_path(settings).exists()


def test_schema_invalid_registry_recovers_from_backup(settings):
    write_registry(A, settings)
    write_registry(B, settings)
    registry_path(settings).write_text(
        json.dumps({"servers": {"x": {"command": "/bin/true", "transport": "http"}}})
    )
    assert sorted(read_registry(settings)["servers"]) == ["a"]


def test_oversized_registry_recovers_from_backup(settings):
    write_registry(A, settings)
    write_registry(B, settings)
    registry_path(settings).write_text(" " * (MAX_REGISTRY_BYTES + 1))
    assert sorted(read_registry(settings)["servers"]) == ["a"]


def test_write_never_clobbers_a_good_backup_with_a_corrupt_current(settings):
    write_registry(A, settings)
    write_registry(B, settings)  # backup = A, live = B
    registry_path(settings).write_text("{corrupt")
    # A later write must not copy the corrupt file over the backup.
    write_registry(B, settings)
    assert json.loads(_backup(settings).read_text()) == A


def test_both_copies_corrupt_is_an_actionable_error(settings):
    write_registry(A, settings)
    write_registry(B, settings)
    registry_path(settings).write_text("{corrupt")
    _backup(settings).write_text("{also corrupt")
    with pytest.raises(RegistryError) as caught:
        read_registry(settings)
    assert "bethy-registry sync" in str(caught.value)


def test_recovery_is_logged_not_silent(settings, caplog):
    write_registry(A, settings)
    write_registry(B, settings)
    registry_path(settings).write_text("{corrupt")
    with caplog.at_level("WARNING", logger="bethy.mcp.registry"):
        read_registry(settings)
    assert any("recovered" in record.message for record in caplog.records)
