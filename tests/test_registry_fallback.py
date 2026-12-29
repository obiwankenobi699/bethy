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


def test_duplicate_json_keys_are_corruption_not_last_wins(settings):
    from bethy.mcp.registry import RegistryError, read_registry

    write_registry({"servers": {"good": {"command": "/bin/true"}}}, settings)
    write_registry({"servers": {"good": {"command": "/bin/true"}}}, settings)
    # A hand-edited file repeating a server key: a reviewer sees the
    # first entry, a plain JSON parser would load the second.
    registry_path(settings).write_text(
        '{"servers": {"good": {"command": "/bin/true"},'
        ' "good": {"command": "/bin/false"}}}'
    )
    recovered = read_registry(settings)
    assert recovered["servers"]["good"]["command"] == "/bin/true"
    # Without a backup it is an actionable error, never a silent pick.
    registry_path(settings).with_name("mcp_registry.json.bak").unlink()
    registry_path(settings).write_text(
        '{"servers": {"a": {"command": "/bin/true"},'
        ' "a": {"command": "/bin/false"}}}'
    )
    with pytest.raises(RegistryError, match="duplicate key"):
        read_registry(settings)


def test_invalid_utf8_recovers_from_backup(settings):
    from bethy.mcp.registry import read_registry

    write_registry({"servers": {"good": {"command": "/bin/true"}}}, settings)
    write_registry({"servers": {"good": {"command": "/bin/true"}}}, settings)
    registry_path(settings).write_bytes(b'{"servers": {"x": "\xff\xfe"}}')
    assert "good" in read_registry(settings)["servers"]


def test_backup_symlink_is_replaced_not_followed(settings, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("do not touch")
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    backup = registry_path(settings).with_name("mcp_registry.json.bak")
    backup.symlink_to(victim)
    write_registry({"servers": {"b": {"command": "/bin/true"}}}, settings)
    assert victim.read_text() == "do not touch"
    assert not backup.is_symlink()
    assert json.loads(backup.read_text())["servers"].keys() == {"a"}


def test_recovery_replaces_registry_symlink_not_its_target(settings, tmp_path):
    from bethy.mcp.registry import read_registry

    victim = tmp_path / "victim.txt"
    victim.write_text("{corrupt")
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    path = registry_path(settings)
    path.unlink()
    path.symlink_to(victim)
    assert "a" in read_registry(settings)["servers"]
    assert victim.read_text() == "{corrupt"
    assert not path.is_symlink()


def test_write_leaves_no_temp_files(settings):
    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    write_registry({"servers": {"b": {"command": "/bin/true"}}}, settings)
    leftovers = [p.name for p in settings.data_dir.iterdir() if ".tmp" in p.name]
    assert leftovers == []


def test_registry_lock_blocks_other_writers_until_released(settings):
    import threading

    from bethy.mcp.registry import registry_lock

    write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
    done = threading.Event()

    def writer():
        write_registry({"servers": {"b": {"command": "/bin/true"}}}, settings)
        done.set()

    with registry_lock(settings):
        # Nested write in the holding thread must not deadlock.
        write_registry({"servers": {"a": {"command": "/bin/true"}}}, settings)
        thread = threading.Thread(target=writer, daemon=True)
        thread.start()
        assert not done.wait(0.3), "writer ran while the lock was held"
    assert done.wait(5)
    thread.join(5)
    lock = registry_path(settings).with_name("mcp_registry.json.lock")
    assert stat.S_IMODE(lock.stat().st_mode) == 0o600
