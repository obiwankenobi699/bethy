"""Schema validation for the local MCP server registry.

The registry is a launch catalog: every entry names an executable that
BETHY or an MCP client may run. It is therefore validated like
security-sensitive configuration, not like a cache:

- server names are strict identifiers (bounded, no path separators);
- entries may only carry allowlisted fields — an unknown field is
  rejected instead of being silently preserved and later interpreted
  by some other client;
- the only supported transport is ``stdio`` (the only one BETHY can
  launch); anything else is refused rather than recorded as a promise
  the runtime cannot keep;
- ``requires_env`` holds environment variable *names* only, and
  plaintext secret-looking fields/arguments are rejected — secrets
  belong in the client's environment, never in this file;
- every string and list is bounded, and the catalog itself is capped,
  so a hostile or corrupted file cannot make readers allocate or
  print unbounded output.

Validation is pure: it returns a list of human-readable issues and
never mutates its input. ``registry.read_registry`` treats a file
with issues as corrupt (last-known-good fallback), and
``registry.write_registry`` refuses to write one.
"""

import json
import re

#: Hard bounds. Generous for a personal catalog, small enough that a
#: corrupt/hostile file is cheap to reject.
MAX_SERVERS = 128
MAX_NAME_LENGTH = 64
MAX_COMMAND_LENGTH = 4096
MAX_ARGS = 64
MAX_ARG_LENGTH = 4096
MAX_TOOLS = 128
MAX_SOURCE_LENGTH = 4096
MAX_DESCRIPTION_LENGTH = 512
MAX_REGISTRY_BYTES = 1024 * 1024

#: Fields an entry may carry. Anything else is rejected.
ALLOWED_FIELDS = frozenset(
    {
        "command",
        "args",
        "transport",
        "requires_env",
        "source",
        "tools",
        "enabled",
        "trust",
        "description",
    }
)

#: Transports BETHY can actually launch.
SUPPORTED_TRANSPORTS = frozenset({"stdio"})

#: Trust metadata: builtin (BETHY itself), local (owner-added or
#: discovered on this machine), untrusted (recorded, not launchable
#: until the owner promotes it).
TRUST_LEVELS = frozenset({"builtin", "local", "untrusted"})

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
_ENV_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
_TOOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,127}$")
_BARE_COMMAND_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
#: Characters that only mean something to a shell. A registry command is
#: executed directly, never through a shell, so their presence means the
#: entry was written for a shell (or is an injection attempt).
_SHELL_METACHARS = frozenset(";|&$`<>\n\r")

#: Field names that would hold a plaintext secret. Their presence is
#: rejected outright; ``requires_env`` (names only) is the supported
#: way to declare a secret dependency.
_SECRET_FIELDS = frozenset(
    {
        "api_key",
        "apikey",
        "token",
        "access_token",
        "secret",
        "password",
        "passwd",
        "env",
        "environment",
        "headers",
        "authorization",
    }
)

#: ``--api-key=...`` style arguments embed the secret in the catalog.
_SECRET_ARG_RE = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|auth[_-]?token|secret|password|passwd)\s*="
)


def _check_string(
    issues: list[str], label: str, value: object, max_length: int
) -> bool:
    """Append an issue unless value is a bounded, control-free string."""
    if not isinstance(value, str) or not value:
        issues.append(f"{label} must be a non-empty string")
        return False
    if len(value) > max_length:
        issues.append(f"{label} exceeds {max_length} characters")
        return False
    if any(ord(char) < 0x20 for char in value):
        issues.append(f"{label} contains control characters")
        return False
    return True


def _check_string_list(
    issues: list[str],
    label: str,
    value: object,
    max_items: int,
    max_length: int,
) -> list[str]:
    if not isinstance(value, list):
        issues.append(f"{label} must be a list of strings")
        return []
    if len(value) > max_items:
        issues.append(f"{label} exceeds {max_items} items")
    strings = []
    for index, item in enumerate(value[:max_items]):
        if _check_string(issues, f"{label}[{index}]", item, max_length):
            strings.append(item)
    return strings


def validate_server_entry(name: object, entry: object) -> list[str]:
    """Return validation issues for one registry entry (empty = valid)."""
    issues: list[str] = []
    if not isinstance(name, str) or not _NAME_RE.match(name):
        issues.append(
            f"server name {name!r} is not a valid identifier "
            f"(letters, digits, '_' or '-', starting with a letter or '_', "
            f"at most {MAX_NAME_LENGTH} characters)"
        )
        label = repr(name)
    else:
        label = name
    if not isinstance(entry, dict):
        issues.append(f"{label}: entry must be an object")
        return issues

    for field in sorted(entry):
        if field in _SECRET_FIELDS:
            issues.append(
                f"{label}: field '{field}' would store a plaintext secret; "
                "declare the variable name in requires_env instead"
            )
        elif field not in ALLOWED_FIELDS:
            issues.append(f"{label}: unknown field '{field}'")

    if "command" not in entry:
        issues.append(f"{label}: missing required field 'command'")
    elif _check_string(
        issues, f"{label}.command", entry["command"], MAX_COMMAND_LENGTH
    ):
        command = entry["command"]
        if any(char in _SHELL_METACHARS for char in command):
            issues.append(
                f"{label}.command contains shell metacharacters; "
                "commands run directly, never through a shell"
            )
        elif "/" in command and not command.startswith("/"):
            issues.append(
                f"{label}.command {command!r} is a relative path; use an "
                "absolute path or a bare program name"
            )
        elif "/" not in command and not _BARE_COMMAND_RE.match(command):
            issues.append(
                f"{label}.command {command!r} is not a bare program name "
                "or an absolute path"
            )

    if "args" in entry:
        for argument in _check_string_list(
            issues, f"{label}.args", entry["args"], MAX_ARGS, MAX_ARG_LENGTH
        ):
            if _SECRET_ARG_RE.search(argument):
                issues.append(
                    f"{label}: argument embeds a plaintext secret; pass it "
                    "through the environment (requires_env) instead"
                )

    transport = entry.get("transport", "stdio")
    if transport not in SUPPORTED_TRANSPORTS:
        issues.append(
            f"{label}: unsupported transport {transport!r} "
            f"(supported: {', '.join(sorted(SUPPORTED_TRANSPORTS))})"
        )

    if "requires_env" in entry:
        env_names = _check_string_list(
            issues, f"{label}.requires_env", entry["requires_env"], 32, 128
        )
        if len(set(env_names)) != len(env_names):
            issues.append(f"{label}.requires_env contains duplicates")
        for env_name in env_names:
            if not _ENV_NAME_RE.match(env_name):
                issues.append(
                    f"{label}: requires_env entry {env_name!r} is not an "
                    "environment variable name"
                )

    if "tools" in entry:
        tools = _check_string_list(
            issues, f"{label}.tools", entry["tools"], MAX_TOOLS, 128
        )
        if len(set(tools)) != len(tools):
            issues.append(f"{label}.tools contains duplicates")
        for tool in tools:
            if not _TOOL_RE.match(tool):
                issues.append(f"{label}: tool name {tool!r} is not valid")

    if "source" in entry:
        _check_string(
            issues, f"{label}.source", entry["source"], MAX_SOURCE_LENGTH
        )
    if "description" in entry:
        _check_string(
            issues,
            f"{label}.description",
            entry["description"],
            MAX_DESCRIPTION_LENGTH,
        )
    if "enabled" in entry and not isinstance(entry["enabled"], bool):
        issues.append(f"{label}.enabled must be true or false")
    if "trust" in entry and entry["trust"] not in TRUST_LEVELS:
        issues.append(
            f"{label}: trust must be one of {', '.join(sorted(TRUST_LEVELS))}"
        )
    elif entry.get("trust") == "builtin" and name != "bethy":
        # 'builtin' means "ships with BETHY"; another entry claiming it
        # is impersonation, however it got into the file.
        issues.append(f"{label}: only the built-in 'bethy' server may be 'builtin'")
    elif name == "bethy" and "trust" in entry and entry["trust"] != "builtin":
        issues.append("bethy: the built-in server's trust is fixed at 'builtin'")
    return issues


def is_valid_server_name(name: object) -> bool:
    """True when name satisfies the registry's strict name rule."""
    return isinstance(name, str) and bool(_NAME_RE.match(name))


def validate_registry(registry: object) -> list[str]:
    """Return validation issues for a whole registry document."""
    if not isinstance(registry, dict):
        return ["registry must be a JSON object"]
    issues: list[str] = []
    for field in sorted(registry):
        if field != "servers":
            issues.append(f"registry: unknown top-level field '{field}'")
    servers = registry.get("servers", {})
    if not isinstance(servers, dict):
        return issues + ["registry.servers must be an object"]
    if len(servers) > MAX_SERVERS:
        issues.append(
            f"registry has {len(servers)} servers, exceeding the "
            f"{MAX_SERVERS} limit"
        )
    seen: dict[str, str] = {}
    for name in sorted(servers, key=str)[:MAX_SERVERS]:
        if isinstance(name, str):
            folded = name.casefold()
            if folded in seen:
                # 'Foo' and 'foo' are distinct JSON keys but the same
                # server to a human and on case-insensitive filesystems;
                # allowing both makes every later lookup ambiguous.
                issues.append(
                    f"server names {seen[folded]!r} and {name!r} differ "
                    "only by case"
                )
            else:
                seen[folded] = name
        issues.extend(validate_server_entry(name, servers[name]))
    return issues


class DuplicateKeyError(ValueError):
    """A JSON object repeated a key; the later value would silently win."""


def _object_without_duplicates(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"duplicate key {key!r}")
        result[key] = value
    return result


def loads_strict_json(text: str) -> object:
    """Parse JSON, rejecting duplicate keys at every level.

    Plain ``json.loads`` keeps only the last value of a repeated key,
    so a registry (or an import file) could show one entry to a human
    reviewer and load a different one. That ambiguity is corruption.
    """
    return json.loads(text, object_pairs_hook=_object_without_duplicates)
