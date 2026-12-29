"""Tests for registry search/filter summaries.

Summaries feed the CLI and the planned UI, so they must make defaults
explicit and must never carry launch arguments or secret values.
"""

import pytest

from bethy.mcp.query import QueryError, get_server, search_servers

REGISTRY = {
    "servers": {
        "bethy": {
            "command": "/usr/bin/python3",
            "args": ["-m", "bethy.mcp.server"],
            "tools": ["list_sites", "recall_memory"],
        },
        "pomerado": {
            "command": "/usr/bin/node",
            "args": ["mint", "--root", "/home/owner/private"],
            "requires_env": ["OPENAI_API_KEY"],
            "description": "Mints website integrations",
            "trust": "local",
        },
        "sketchy": {
            "command": "/opt/sketchy/run",
            "args": [],
            "enabled": False,
            "trust": "untrusted",
        },
    }
}


def names(results):
    return [result["name"] for result in results]


def test_summaries_make_defaults_explicit_and_hide_args():
    results = search_servers(REGISTRY)
    assert names(results) == ["bethy", "pomerado", "sketchy"]
    bethy = results[0]
    assert bethy["transport"] == "stdio"
    assert bethy["enabled"] is True
    assert bethy["trust"] == "builtin"
    for result in results:
        assert "args" not in result
    assert "/home/owner/private" not in repr(results)


def test_query_matches_name_description_and_tools_case_insensitively():
    assert names(search_servers(REGISTRY, query="POMER")) == ["pomerado"]
    assert names(search_servers(REGISTRY, query="website")) == ["pomerado"]
    assert names(search_servers(REGISTRY, query="recall")) == ["bethy"]
    assert search_servers(REGISTRY, query="nope") == []


def test_filters_compose():
    assert names(search_servers(REGISTRY, enabled=False)) == ["sketchy"]
    assert names(search_servers(REGISTRY, trust="untrusted")) == ["sketchy"]
    assert names(search_servers(REGISTRY, tool="list_sites")) == ["bethy"]
    assert names(search_servers(REGISTRY, requires_env="OPENAI_API_KEY")) == [
        "pomerado"
    ]
    assert search_servers(REGISTRY, enabled=True, trust="untrusted") == []


def test_unknown_trust_is_an_error_not_an_empty_result():
    with pytest.raises(QueryError, match="unknown trust"):
        search_servers(REGISTRY, trust="trusted-ish")


def test_get_server_and_missing_server():
    assert get_server(REGISTRY, "pomerado")["requires_env"] == ["OPENAI_API_KEY"]
    assert get_server(REGISTRY, "ghost") is None
    assert search_servers({"servers": {}}) == []
    assert search_servers({}) == []
