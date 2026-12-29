"""Adversarial tests for MCP registry schema validation.

The registry names executables, so invalid entries must be refused on
write and treated as corruption on read — never silently preserved
for another client to interpret.
"""

import json

import pytest

from bethy.config import Settings
from bethy.mcp.registry import (
    RegistryError,
    read_registry,
    registry_path,
    write_registry,
)
from bethy.mcp.validation import (
    MAX_SERVERS,
    validate_registry,
    validate_server_entry,
)

VALID = {"command": "/usr/bin/node", "args": ["server.mjs"], "transport": "stdio"}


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


def test_a_minimal_legacy_entry_is_valid():
    # Pre-hardening entries (no enabled/trust) must keep loading.
    assert validate_server_entry("shop", {"command": "/bin/true", "args": []}) == []
    assert validate_registry({"servers": {"shop": VALID}}) == []


@pytest.mark.parametrize(
    "name",
    ["", "has space", "../escape", "a/b", "9lives", "-dash", "x" * 65, "semi;colon"],
)
def test_invalid_server_names_are_rejected(name):
    assert validate_server_entry(name, VALID)


@pytest.mark.parametrize(
    "entry",
    [
        {},
        {"command": ""},
        {"command": 42},
        {"command": "/bin/true", "args": "not-a-list"},
        {"command": "/bin/true", "args": [42]},
        {"command": "/bin/true", "args": ["x" * 5000]},
        {"command": "/bin/true", "transport": "http"},
        {"command": "/bin/true", "transport": "sse"},
        {"command": "/bin/true", "unknown_field": True},
        {"command": "/bin/true", "enabled": "yes"},
        {"command": "/bin/true", "trust": "root"},
        {"command": "/bin/true", "requires_env": ["lowercase"]},
        {"command": "/bin/true", "requires_env": ["KEY=value"]},
        {"command": "/bin/true", "tools": ["not a tool"]},
        {"command": "/bin/true\nrm -rf /"},
    ],
)
def test_invalid_entries_are_rejected(entry):
    assert validate_server_entry("shop", entry)


@pytest.mark.parametrize(
    "entry",
    [
        {"command": "/bin/true", "api_key": "sk-live"},
        {"command": "/bin/true", "env": {"OPENAI_API_KEY": "sk-live"}},
        {"command": "/bin/true", "headers": {"Authorization": "Bearer x"}},
        {"command": "/bin/true", "args": ["--api-key=sk-live"]},
        {"command": "/bin/true", "args": ["--password=hunter2"]},
    ],
)
def test_plaintext_secrets_are_rejected(entry):
    issues = validate_server_entry("shop", entry)
    assert issues
    assert any("secret" in issue for issue in issues)


def test_requires_env_names_are_accepted():
    entry = dict(VALID, requires_env=["OPENAI_API_KEY"])
    assert validate_server_entry("pomerado", entry) == []


def test_unknown_top_level_fields_are_rejected():
    assert validate_registry({"servers": {}, "extra": {}})


def test_catalog_size_is_bounded():
    servers = {f"s{i}": VALID for i in range(MAX_SERVERS + 1)}
    assert any("limit" in issue for issue in validate_registry({"servers": servers}))


def test_write_refuses_an_invalid_registry(settings):
    with pytest.raises(RegistryError, match="refusing to write"):
        write_registry(
            {"servers": {"bad name": VALID}}, settings
        )
    assert not registry_path(settings).exists()


def test_read_treats_schema_invalid_file_as_corruption(settings):
    registry_path(settings).write_text(
        json.dumps({"servers": {"shop": {"transport": "http"}}})
    )
    with pytest.raises(RegistryError, match="failed validation"):
        read_registry(settings)


def test_case_only_duplicate_names_are_rejected():
    issues = validate_registry(
        {
            "servers": {
                "Foo": {"command": "/bin/true"},
                "foo": {"command": "/bin/true"},
            }
        }
    )
    assert any("differ only by case" in issue for issue in issues)


def test_duplicate_env_and_tool_entries_are_rejected():
    entry = {
        "command": "/bin/true",
        "requires_env": ["OPENAI_API_KEY", "OPENAI_API_KEY"],
        "tools": ["recall", "recall"],
    }
    issues = validate_server_entry("mine", entry)
    assert any("requires_env contains duplicates" in i for i in issues)
    assert any("tools contains duplicates" in i for i in issues)


def test_builtin_trust_cannot_be_claimed_or_dropped():
    claimed = validate_server_entry(
        "mine", {"command": "/bin/true", "trust": "builtin"}
    )
    assert any("only the built-in" in issue for issue in claimed)
    dropped = validate_server_entry(
        "bethy", {"command": "/bin/true", "trust": "local"}
    )
    assert any("fixed at 'builtin'" in issue for issue in dropped)
    # Legacy bethy entry without trust stays valid.
    assert validate_server_entry("bethy", {"command": "/bin/true"}) == []


@pytest.mark.parametrize(
    "command",
    ["./run.sh", "../run.sh", "bin/run", "~/run", "node; rm -rf /", "a|b", ""],
)
def test_shell_or_relative_commands_are_rejected(command):
    assert validate_server_entry("mine", {"command": command})


@pytest.mark.parametrize("command", ["node", "python3.11", "/usr/bin/node"])
def test_bare_and_absolute_commands_are_accepted(command):
    assert validate_server_entry("mine", {"command": command}) == []
