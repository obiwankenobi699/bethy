"""Health and validation reporting for the MCP registry.

Reporting is a pure read and never launches a server: it checks the
catalog's schema, whether each command exists and is executable, and
the trust/enabled metadata. That is exactly what a UI or an owner
needs to see *before* anything is started, and it is safe to run at
any time — including when the registry is corrupt, which is reported
as a status instead of raised as a traceback.
"""

import json
import os
import shutil
from pathlib import Path

from bethy.config import Settings
from bethy.mcp.registry import RegistryError, read_registry, registry_path
from bethy.mcp.validation import (
    MAX_REGISTRY_BYTES,
    loads_strict_json,
    validate_registry,
    validate_server_entry,
)


def default_trust(name: str, entry: dict) -> str:
    """Trust for entries written before trust metadata existed."""
    trust = entry.get("trust")
    if isinstance(trust, str):
        return trust
    return "builtin" if name == "bethy" else "local"


def _command_state(command: object) -> tuple[bool, bool]:
    """(exists, executable) for a registry command, without running it."""
    if not isinstance(command, str) or not command:
        return False, False
    if "/" in command:
        path = Path(command).expanduser()
        return path.exists(), path.is_file() and os.access(path, os.X_OK)
    resolved = shutil.which(command)
    return resolved is not None, resolved is not None


def server_health(name: str, entry: dict) -> dict:
    """Status of one catalog entry. Pure inspection, no launching."""
    issues = validate_server_entry(name, entry)
    command = entry.get("command") if isinstance(entry, dict) else None
    exists, executable = _command_state(command)
    enabled = entry.get("enabled", True) if isinstance(entry, dict) else True
    trust = default_trust(name, entry) if isinstance(entry, dict) else "untrusted"
    requires_env = entry.get("requires_env", []) if isinstance(entry, dict) else []
    if not isinstance(requires_env, list):
        requires_env = []
    # Names only: health reports which declared variables are absent
    # from this process's environment, never any value.
    missing_env = [
        env_name
        for env_name in requires_env
        if isinstance(env_name, str) and env_name not in os.environ
    ]
    if issues:
        status = "error"
    elif not enabled:
        status = "disabled"
    elif not exists or not executable:
        status = "degraded"
    elif trust == "untrusted":
        status = "degraded"
    elif missing_env:
        status = "degraded"
    else:
        status = "ok"
    return {
        "name": name,
        "status": status,
        "transport": entry.get("transport", "stdio") if isinstance(entry, dict) else None,
        "command": command,
        "command_exists": exists,
        "command_executable": executable,
        "enabled": bool(enabled),
        "trust": trust,
        "requires_env": requires_env,
        "missing_env": missing_env,
        "issues": issues,
    }


def registry_health(settings: Settings | None = None) -> dict:
    """Overall catalog health for the CLI and the planned UI.

    A corrupt registry with a usable backup reports the recovered
    catalog (read_registry logs the recovery); an unrecoverable one
    reports ``status: error`` with the actionable message.
    """
    path = registry_path(settings)
    backup = path.with_name(path.name + ".bak")
    # Snapshot both files before reading: read_registry may recover
    # the live file from the backup, and the report must say so
    # instead of presenting the recovered catalog as untouched.
    live = _validate_file(path)
    backup_state = _validate_file(backup)
    report: dict = {
        "registry_path": str(path),
        "registry_present": live["present"],
        "live_file_valid": live["valid"],
        "backup_present": backup_state["present"],
        "backup_valid": bool(
            backup_state["present"] and backup_state["valid"]
        ),
        "recovered_from_backup": False,
        "servers": [],
        "counts": {"total": 0, "ok": 0, "degraded": 0, "disabled": 0, "error": 0},
    }
    try:
        registry = read_registry(settings)
    except RegistryError as error:
        report["status"] = "error"
        report["error"] = str(error)
        return report
    report["recovered_from_backup"] = bool(
        report["backup_valid"]
        and (not live["present"] or not live["valid"])
    )
    report["registry_present"] = path.is_file()
    servers = [
        server_health(name, entry)
        for name, entry in sorted(registry.get("servers", {}).items())
    ]
    report["servers"] = servers
    for server in servers:
        report["counts"]["total"] += 1
        report["counts"][server["status"]] += 1
    if report["counts"]["error"]:
        report["status"] = "error"
    elif report["counts"]["degraded"] or report["counts"]["disabled"]:
        report["status"] = "degraded"
    else:
        report["status"] = "ok"
    return report


def validate_registry_file(settings: Settings | None = None) -> dict:
    """Validate the live registry file exactly as it sits on disk.

    Unlike read_registry this never recovers from the backup — it is
    the diagnostic that tells the owner whether the live file itself
    is sound.
    """
    return _validate_file(registry_path(settings))


def _validate_file(path: Path) -> dict:
    if not path.is_file():
        return {"path": str(path), "present": False, "valid": True, "issues": []}
    if path.stat().st_size > MAX_REGISTRY_BYTES:
        return {
            "path": str(path),
            "present": True,
            "valid": False,
            "issues": [f"file exceeds the {MAX_REGISTRY_BYTES}-byte registry limit"],
        }
    try:
        registry = loads_strict_json(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError) as error:
        return {
            "path": str(path),
            "present": True,
            "valid": False,
            "issues": [f"not valid JSON ({error})"],
        }
    issues = validate_registry(registry)
    return {"path": str(path), "present": True, "valid": not issues, "issues": issues}


def doctor_hints(report: dict) -> list[str]:
    """Actionable next steps for a health report, in owner language.

    Hints name the exact command to run; they never include launch
    arguments or secret values.
    """
    hints = []
    if "error" in report:
        hints.append(
            "Registry is unreadable and no usable backup exists: fix the "
            "file, or delete it and run `bethy-registry sync`."
        )
        return hints
    if report.get("recovered_from_backup"):
        hints.append(
            "The live registry was missing or corrupt and was recovered "
            "from the last-known-good backup; check the catalog, then "
            "run `bethy-registry validate`."
        )
    if not report["registry_present"]:
        hints.append(
            "No registry file yet: run `bethy-registry sync` to build "
            "the catalog, or `bethy-registry add` for one server."
        )
    for server in report["servers"]:
        name = server["name"]
        if server["status"] == "error":
            hints.append(
                f"{name}: entry is invalid ({'; '.join(server['issues'])}); "
                f"fix it or `bethy-registry remove {name}`."
            )
        elif server["status"] == "disabled":
            hints.append(
                f"{name}: disabled; `bethy-registry enable {name}` to use it."
            )
        elif not server["command_exists"]:
            hints.append(
                f"{name}: command {server['command']} does not exist; "
                "reinstall it, re-add the server, or disable it."
            )
        elif not server["command_executable"]:
            hints.append(
                f"{name}: command {server['command']} is not executable; "
                "check its permissions or re-add the server."
            )
        elif server["trust"] == "untrusted":
            hints.append(
                f"{name}: trust is 'untrusted'; review it, then "
                f"`bethy-registry trust {name} local` to promote it."
            )
        if server.get("missing_env"):
            hints.append(
                f"{name}: {', '.join(server['missing_env'])} not set in "
                "this environment; the MCP client must provide it "
                "(values never go in the registry)."
            )
        elif server["requires_env"]:
            hints.append(
                f"{name}: needs {', '.join(server['requires_env'])} in the "
                "MCP client's environment (values never go in the registry)."
            )
    if report["status"] == "ok" and not hints:
        hints.append("Catalog is healthy; nothing to do.")
    return hints
