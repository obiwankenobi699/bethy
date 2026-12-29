"""Local catalog of MCP servers BETHY can launch on demand.

Correctness rules (B-15, B-31, B-32):

- ``list`` and ``export`` are pure reads. Only ``sync`` (and
  ``add``/``remove``) ever write the registry. Earlier, asking to
  *list* the catalog silently re-synced it first — a read with side
  effects, run against a CWD-relative integrations folder.
- Paths resolve from the repository root, never the caller's CWD.
- ``sync`` reconciles: integrations deleted from disk lose their
  registry entries, and sync never overwrites an entry it does not
  manage (a manually added server of the same name survives).
- ``export`` preserves every stored field (transport, requires_env,
  source, tools) — dropping requires_env used to lose Pomerado's
  OPENAI_API_KEY requirement.
- A corrupt registry file is recovered from the ``.bak`` copy kept by
  the writer, or reported with an actionable error — never a raw
  JSON traceback.
- When neither mise nor node is on PATH, sync registers nothing
  instead of a phantom ``node`` command that cannot run.
"""

import argparse
import contextlib
import json
import logging
import os
import shutil
import sys
import threading
import tempfile
from pathlib import Path

from bethy.config import REPO_ROOT, Settings, load_settings
from bethy.mcp.validation import (
    MAX_REGISTRY_BYTES,
    TRUST_LEVELS,
    is_valid_server_name,
    loads_strict_json,
    validate_registry,
)

logger = logging.getLogger(__name__)

#: Value of the ``source`` field on entries sync_integrations manages.
SYNC_SOURCE = "pomerado"


class RegistryError(RuntimeError):
    """The registry file is unreadable and could not be recovered.

    ``code`` is the stable machine-readable category the CLI ``--json``
    errors and the UI API surface; the message stays human-actionable
    and secret-free.
    """

    code = "registry_error"


class ServerNotFoundError(RegistryError):
    """The named server is not in the catalog."""

    code = "not_found"


def registry_path(settings: Settings | None = None) -> Path:
    settings = settings if settings is not None else load_settings()
    return settings.data_dir / "mcp_registry.json"


def _backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


try:
    import fcntl
except ImportError:  # pragma: no cover - Windows has no fcntl
    fcntl = None  # type: ignore[assignment]

_lock_state = threading.local()


@contextlib.contextmanager
def registry_lock(settings: Settings | None = None):
    """Exclusive lock serializing registry read-modify-write cycles.

    Atomic renames stop torn files, but two processes that both read,
    modify, and write back still lose one update (setup registering
    the built-in while the owner runs ``add``, say). Mutating
    operations hold this lock across the whole cycle; ``write_registry``
    takes it too, so a bare write cannot interleave with a cycle.
    Re-entrant within one thread (a cycle ends in a write), exclusive
    across threads and processes via ``flock`` on a lock file beside
    the registry. Where ``flock`` is unavailable the lock degrades to
    in-process only rather than failing the write.
    """
    path = registry_path(settings)
    held = getattr(_lock_state, "held", None)
    if held is None:
        held = _lock_state.held = {}
    key = str(path)
    if held.get(key):
        held[key] += 1
        try:
            yield
        finally:
            held[key] -= 1
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    handle = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        held[key] = 1
        try:
            yield
        finally:
            held[key] = 0
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)


def _parse_registry(text: str, origin: Path) -> dict:
    try:
        registry = loads_strict_json(text)
    except ValueError as error:
        raise RegistryError(f"{origin} is not valid JSON ({error})") from error
    if not isinstance(registry, dict) or not isinstance(
        registry.get("servers", {}), dict
    ):
        raise RegistryError(f"{origin} does not have the expected registry shape")
    registry.setdefault("servers", {})
    issues = validate_registry(registry)
    if issues:
        # A schema-invalid catalog is corruption, not configuration:
        # read_registry falls back to the last-known-good copy.
        shown = "; ".join(issues[:5])
        if len(issues) > 5:
            shown += f"; and {len(issues) - 5} more"
        raise RegistryError(f"{origin} failed validation: {shown}")
    return registry


def _load_registry_file(path: Path) -> dict:
    """Parse and validate one registry file, or raise RegistryError."""
    size = path.stat().st_size
    if size > MAX_REGISTRY_BYTES:
        raise RegistryError(
            f"{path} is {size} bytes, exceeding the "
            f"{MAX_REGISTRY_BYTES}-byte registry limit"
        )
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        # Not valid UTF-8 is corruption like any other: it must take
        # the last-known-good path, not escape as a traceback.
        raise RegistryError(f"{path} is not valid UTF-8 ({error})") from error
    return _parse_registry(text, path)


def _fsync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Replace path with data atomically: temp + fsync + rename.

    The temp file is unique and in the same directory, so concurrent
    writers cannot clobber each other's staging file and the rename
    stays on one filesystem. ``os.replace`` replaces a symlink itself
    rather than following it, so a planted symlink at the target can
    never redirect the write onto another file. The result is always
    a regular file with mode 0600, and the directory is fsynced so
    the rename itself survives a crash.
    """
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=path.name + ".", suffix=".tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    _fsync_directory(path.parent)


def _recover_from_backup(path: Path) -> dict | None:
    """Restore the last-known-good copy over a bad/missing registry.

    Returns the recovered registry, or None when there is no usable
    backup. Recovery is logged — falling back must never be silent.
    """
    backup = _backup_path(path)
    if not backup.is_file():
        return None
    try:
        registry = _load_registry_file(backup)
    except (RegistryError, OSError):
        return None
    logger.warning(
        "Registry %s was missing or corrupt; recovered from %s", path, backup
    )
    # Atomic restore: a crash mid-recovery must not leave a torn
    # registry, and a symlink planted at the registry path is
    # replaced, never followed onto its target.
    _atomic_write_bytes(path, backup.read_bytes())
    return registry


def read_registry(settings: Settings | None = None) -> dict:
    path = registry_path(settings)
    if not path.exists():
        # A deleted registry with a surviving backup is an accident
        # to recover from, not an empty catalog. (To reset on
        # purpose, delete the .bak file as well.)
        recovered = _recover_from_backup(path)
        return recovered if recovered is not None else {"servers": {}}
    try:
        return _load_registry_file(path)
    except (RegistryError, OSError) as error:
        recovered = _recover_from_backup(path)
        if recovered is not None:
            return recovered
        raise RegistryError(
            f"{error}. Fix the file, restore it from {_backup_path(path)}, "
            "or delete it and re-run `bethy-registry sync`."
        ) from error


def write_registry(registry: dict, settings: Settings | None = None) -> None:
    with registry_lock(settings):
        issues = validate_registry(registry)
        if issues:
            shown = "; ".join(issues[:5])
            if len(issues) > 5:
                shown += f"; and {len(issues) - 5} more"
            raise RegistryError(f"refusing to write an invalid registry: {shown}")
        path = registry_path(settings)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_file():
            # Keep the last *good* state as the recovery copy. Backing up
            # a corrupt current file would destroy the last-known-good
            # copy exactly when it is needed.
            try:
                _load_registry_file(path)
            except (RegistryError, OSError):
                logger.warning(
                    "Current registry %s is unreadable; keeping the "
                    "existing backup untouched",
                    path,
                )
            else:
                # The backup gets the same atomic treatment as the live
                # file: copying in place could leave a torn .bak after a
                # crash, and would follow a planted symlink.
                _atomic_write_bytes(_backup_path(path), path.read_bytes())
        _atomic_write_bytes(
            path, (json.dumps(registry, indent=2) + "\n").encode("utf-8")
        )


def register_builtin(python: Path, settings: Settings | None = None) -> None:
    with registry_lock(settings):
        registry = read_registry(settings)
        registry.setdefault("servers", {})["bethy"] = {
            "command": str(python.absolute()),
            "args": ["-m", "bethy.mcp.server"],
            "transport": "stdio",
            "tools": ["list_sites", "check_attendance", "recall_memory"],
            "enabled": True,
            "trust": "builtin",
        }
        write_registry(registry, settings)


def register_pomerado(source: Path, root: Path, settings: Settings | None = None) -> bool:
    with registry_lock(settings):
        launcher = source / "dist" / "typescript" / "src" / "standalone" / "mcp-cli.js"
        if not launcher.is_file():
            return False
        mise = shutil.which("mise")
        node = shutil.which("node")
        if not mise and not node:
            return False
        registry = read_registry(settings)
        registry.setdefault("servers", {})["pomerado"] = {
            "command": mise or node,
            "args": (["exec", "node@24.21.0", "--", "node"] if mise else [])
            + [str(launcher.resolve()), "mint", "--root", str(root.resolve())],
            "transport": "stdio",
            "requires_env": ["OPENAI_API_KEY"],
            "source": str(source.resolve()),
            "enabled": True,
            "trust": "local",
        }
        write_registry(registry, settings)
        return True


def _node_runtime() -> tuple[str | None, list[str], str | None]:
    """Resolve how to run a Node launcher: (command, prefix_args, node_arg).

    Returns (None, [], None) when neither mise nor node is available —
    callers must skip registration rather than record a phantom
    ``node`` command (B-32).
    """
    mise = shutil.which("mise")
    node = shutil.which("node")
    if mise:
        return mise, ["exec", "node@24.21.0", "--"], node or "node"
    if node:
        return node, [], node
    return None, [], None


def sync_integrations(root: Path, settings: Settings | None = None) -> list[str]:
    """Reconcile the registry with the local integrations folder.

    Adds/updates entries for integrations present on disk, removes
    sync-managed entries whose integration was deleted, and leaves
    entries it does not manage (built-in, Pomerado launcher, manually
    added) untouched. Returns the names registered from disk.
    """
    with registry_lock(settings):
        registry = read_registry(settings)
        servers = registry.setdefault("servers", {})
        found = []
        command, prefix_args, node_arg = _node_runtime()
        if root.is_dir() and command is not None:
            for launcher in sorted(root.glob("*/mcp.mjs")):
                name = launcher.parent.name
                if not (launcher.parent / "mcp.json").is_file():
                    continue
                if not is_valid_server_name(name) or name == "bethy":
                    logger.warning(
                        "Skipping integration %r: not a valid server name",
                        name,
                    )
                    continue
                folded = {key.casefold(): key for key in servers}
                folded.update({key.casefold(): key for key in found})
                clash = folded.get(name.casefold())
                if clash is not None and clash != name:
                    logger.warning(
                        "Skipping integration %s: name differs only by "
                        "case from registered server %s",
                        name,
                        clash,
                    )
                    continue
                existing = servers.get(name)
                if existing is not None and existing.get("source") != SYNC_SOURCE:
                    # A manually registered server with this name: sync
                    # does not overwrite entries it does not manage.
                    logger.warning(
                        "Skipping integration %s: a manually registered "
                        "server already uses that name",
                        name,
                    )
                    continue
                servers[name] = {
                    "command": command,
                    "args": prefix_args + [node_arg, str(launcher.resolve())]
                    if prefix_args
                    else [str(launcher.resolve())],
                    "transport": "stdio",
                    "source": SYNC_SOURCE,
                    "enabled": True,
                    "trust": "local",
                }
                found.append(name)
        elif root.is_dir():
            logger.warning(
                "No mise or node runtime on PATH; no integrations registered"
            )
        # Reconcile deletions: a sync-managed entry whose integration is
        # gone from disk leaves the registry (B-31). Only when the root
        # itself exists — a missing root means a wrong path, and wiping
        # every managed entry on a typo would lose data.
        if root.is_dir():
            for name in [
                name
                for name, entry in servers.items()
                if entry.get("source") == SYNC_SOURCE and name not in found
            ]:
                del servers[name]
        write_registry(registry, settings)
        return found


def add_server(
    name: str,
    executable: Path,
    arguments: list[str] | None = None,
    settings: Settings | None = None,
) -> dict:
    """Register one owner-chosen local server, under the registry lock.

    The name must satisfy the same strict rule validation enforces
    (hyphens allowed, unlike the old ``isidentifier`` check), must not
    be the built-in, and must not collide with an existing entry even
    by case. The executable must exist locally and be executable;
    arguments are validated by the write (secret-shaped ones refuse).
    """
    if not is_valid_server_name(name) or name == "bethy":
        raise RegistryError("choose a simple name other than bethy")
    resolved = Path(executable).expanduser().resolve()
    if not resolved.is_file() or not os.access(resolved, os.X_OK):
        raise RegistryError("executable must be an existing local program")
    with registry_lock(settings):
        registry = read_registry(settings)
        servers = registry.setdefault("servers", {})
        clash = next(
            (key for key in servers if key.casefold() == name.casefold()),
            None,
        )
        if clash is not None:
            raise RegistryError(
                f"server '{clash}' is already registered; "
                "remove it before re-adding"
            )
        servers[name] = {
            "command": str(resolved),
            "args": list(arguments or []),
            "transport": "stdio",
            "enabled": True,
            "trust": "local",
        }
        write_registry(registry, settings)
    return {"name": name, "command": str(resolved)}


def remove_server(name: str, settings: Settings | None = None) -> dict:
    """Remove one server under the registry lock; built-in is fixed."""
    if name == "bethy":
        raise RegistryError("the built-in BETHY server cannot be removed")
    with registry_lock(settings):
        registry = read_registry(settings)
        servers = registry.setdefault("servers", {})
        if servers.pop(name, None) is None:
            raise ServerNotFoundError(f"server '{name}' is not registered")
        write_registry(registry, settings)
    return {"name": name, "removed": True}


def _entry_or_raise(registry: dict, name: str) -> dict:
    entry = registry.get("servers", {}).get(name)
    if entry is None:
        raise ServerNotFoundError(f"server '{name}' is not registered")
    return entry


def set_enabled(
    name: str, enabled: bool, settings: Settings | None = None
) -> dict:
    """Enable or disable one server. Idempotent; returns the change.

    Disabling is the safe alternative to removal: the entry, its trust
    metadata, and its launch command stay recorded, but health and
    export mark it disabled so clients must not launch it. The
    built-in server may be disabled too — the change is reversible
    and the owner is the authority over their own catalog.
    """
    with registry_lock(settings):
        registry = read_registry(settings)
        entry = _entry_or_raise(registry, name)
        changed = entry.get("enabled", True) is not enabled
        if changed:
            entry["enabled"] = enabled
            write_registry(registry, settings)
        return {"name": name, "enabled": enabled, "changed": changed}


def set_trust(name: str, trust: str, settings: Settings | None = None) -> dict:
    """Set one server's trust level. Idempotent; returns the change.

    Trust is owner-asserted metadata, never inferred: promoting an
    ``untrusted`` entry to ``local`` is an explicit act. The built-in
    server's trust is fixed at ``builtin``, and no other entry may
    claim it — that label means "ships with BETHY", not "trusted a
    lot".
    """
    with registry_lock(settings):
        if trust not in TRUST_LEVELS:
            raise RegistryError(
                f"unknown trust level {trust!r} "
                f"(choose from {', '.join(sorted(TRUST_LEVELS))})"
            )
        if name == "bethy" and trust != "builtin":
            raise RegistryError("the built-in BETHY server's trust is fixed")
        if name != "bethy" and trust == "builtin":
            raise RegistryError("only the built-in BETHY server may be 'builtin'")
        registry = read_registry(settings)
        entry = _entry_or_raise(registry, name)
        current = entry.get(
            "trust", "builtin" if name == "bethy" else "local"
        )
        changed = current != trust
        if changed:
            entry["trust"] = trust
            write_registry(registry, settings)
        return {"name": name, "trust": trust, "changed": changed}


def export_registry(registry: dict) -> dict:
    """The standard mcpServers document, preserving every stored field.

    The registry is validated first: exporting an invalid catalog
    would hand another client a launch list BETHY itself refuses, and
    a missing command must be an actionable RegistryError, not a
    KeyError. Lists are copied so mutating the export cannot mutate
    the live registry, and servers are sorted for stable diffs.
    """
    issues = validate_registry(registry)
    if issues:
        shown = "; ".join(issues[:5])
        if len(issues) > 5:
            shown += f"; and {len(issues) - 5} more"
        raise RegistryError(f"refusing to export an invalid registry: {shown}")
    exported = {}
    for name, entry in sorted(registry.get("servers", {}).items()):
        server = {
            "command": entry["command"],
            "args": list(entry.get("args", [])),
        }
        for key in ("requires_env", "source", "tools", "description"):
            if key in entry:
                value = entry[key]
                server[key] = list(value) if isinstance(value, list) else value
        # Defaults are explicit in the export: a client must never
        # have to guess transport, enabled state, or trust.
        server["transport"] = entry.get("transport", "stdio")
        server["enabled"] = entry.get("enabled", True)
        server["trust"] = entry.get(
            "trust", "builtin" if name == "bethy" else "local"
        )
        exported[name] = server
    return {"mcpServers": exported}


def write_export(
    destination: Path, registry: dict, force: bool = False
) -> Path:
    """Write the export document to a file, safely.

    The export names launch commands and local paths, so the file is
    mode 0600 like the registry itself. An existing file is never
    overwritten without ``force``, and a symlink destination is
    refused outright — following it could write the catalog over an
    unrelated file, and replacing it would hide that it was a link.
    The write itself is atomic (temp + fsync + rename).
    """
    destination = Path(destination).expanduser()
    if destination.is_symlink():
        raise RegistryError(
            f"refusing to write export through symlink {destination}"
        )
    if destination.exists() and not force:
        raise RegistryError(
            f"{destination} already exists; pass --force to overwrite it"
        )
    document = json.dumps(export_registry(registry), indent=2) + "\n"
    _atomic_write_bytes(destination, document.encode("utf-8"))
    return destination


#: What import does when a name is already registered.
IMPORT_CONFLICT_MODES = frozenset({"fail", "skip", "replace"})


def import_registry(
    document: object,
    settings: Settings | None = None,
    on_conflict: str = "fail",
    trust: str = "untrusted",
) -> dict:
    """Import an ``mcpServers`` (or ``servers``) document into the catalog.

    Import is the dangerous direction — the file names executables —
    so it is all-or-nothing and grants nothing by itself:

    - the whole document is schema-validated before anything writes
      (strict names, stdio only, no plaintext secrets, no unknown
      fields); one bad entry rejects the entire import;
    - the built-in ``bethy`` entry can never be imported;
    - trust and enablement in the file are ignored for new entries:
      they land with the caller's ``trust`` (default ``untrusted``)
      and disabled, until the owner promotes/enables them. A
      ``replace`` keeps the existing entry's trust/enabled, because
      the owner already vetted that name;
    - name conflicts (including case-only differences) follow
      ``on_conflict``: ``fail`` (default, nothing writes), ``skip``,
      or ``replace``.

    Returns {"added": [...], "replaced": [...], "skipped": [...]}.
    """
    if on_conflict not in IMPORT_CONFLICT_MODES:
        raise RegistryError(
            f"unknown conflict mode {on_conflict!r} "
            f"(choose from {', '.join(sorted(IMPORT_CONFLICT_MODES))})"
        )
    if trust not in ("local", "untrusted"):
        raise RegistryError(
            "imported servers may only start as 'local' or 'untrusted'"
        )
    if not isinstance(document, dict):
        raise RegistryError("import document must be a JSON object")
    keys = set(document)
    if keys == {"mcpServers"}:
        imported = document["mcpServers"]
    elif keys == {"servers"}:
        imported = document["servers"]
    else:
        raise RegistryError(
            "import document must contain exactly one of "
            "'mcpServers' or 'servers'"
        )
    if not isinstance(imported, dict):
        raise RegistryError("imported servers must be a JSON object")
    if "bethy" in imported:
        raise RegistryError(
            "the built-in 'bethy' server cannot be imported; "
            "remove it from the document"
        )
    issues = validate_registry({"servers": imported})
    if issues:
        shown = "; ".join(issues[:5])
        if len(issues) > 5:
            shown += f"; and {len(issues) - 5} more"
        raise RegistryError(f"refusing to import an invalid catalog: {shown}")
    with registry_lock(settings):
        registry = read_registry(settings)
        servers = registry.setdefault("servers", {})
        existing_by_folded = {name.casefold(): name for name in servers}
        conflicts = {
            name: existing_by_folded[name.casefold()]
            for name in imported
            if name.casefold() in existing_by_folded
        }
        if conflicts and on_conflict == "fail":
            names = ", ".join(sorted(conflicts))
            raise RegistryError(
                f"import conflicts with already-registered server(s): "
                f"{names}; use --on-conflict skip or replace"
            )
        added, replaced, skipped = [], [], []
        for name in sorted(imported):
            entry = dict(imported[name])
            existing_name = conflicts.get(name)
            if existing_name is not None and on_conflict == "skip":
                skipped.append(name)
                continue
            if existing_name is not None:
                previous = servers.pop(existing_name)
                entry["trust"] = previous.get("trust", "local")
                entry["enabled"] = previous.get("enabled", True)
                replaced.append(name)
            else:
                entry["trust"] = trust
                entry["enabled"] = False
                added.append(name)
            entry.setdefault("transport", "stdio")
            entry.setdefault("args", [])
            servers[name] = entry
        if added or replaced:
            write_registry(registry, settings)
        return {"added": added, "replaced": replaced, "skipped": skipped}


def _default_integrations_root() -> Path:
    return REPO_ROOT / "integrations"


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage BETHY's local MCP catalog")
    commands = parser.add_subparsers(dest="command", required=True)
    list_command = commands.add_parser("list")
    list_command.add_argument("--json", action="store_true", dest="as_json")
    list_command.add_argument(
        "--search", help="substring match on name, description, or tool"
    )
    state = list_command.add_mutually_exclusive_group()
    state.add_argument("--enabled", action="store_true", default=None)
    state.add_argument("--disabled", action="store_false", dest="enabled")
    list_command.add_argument("--trust", choices=sorted(TRUST_LEVELS))
    list_command.add_argument("--tool", help="only servers offering this tool")
    list_command.add_argument(
        "--requires-env", help="only servers declaring this variable name"
    )
    list_command.add_argument(
        "--details",
        action="store_true",
        help="show per-server summaries (launch arguments withheld)",
    )
    show = commands.add_parser("show", help="show one server's summary")
    show.add_argument("name")
    show.add_argument("--json", action="store_true", dest="as_json")
    show.add_argument(
        "--full",
        action="store_true",
        help="include launch arguments (local paths) in the output",
    )
    export = commands.add_parser("export")
    export.add_argument(
        "--output", help="write the export to this file instead of stdout"
    )
    export.add_argument(
        "--force",
        action="store_true",
        help="overwrite --output if it already exists",
    )
    health = commands.add_parser(
        "health", help="report catalog health without launching servers"
    )
    health.add_argument("--json", action="store_true", dest="as_json")
    validate = commands.add_parser(
        "validate", help="validate the live registry file as it sits on disk"
    )
    validate.add_argument("--json", action="store_true", dest="as_json")
    doctor = commands.add_parser(
        "doctor", help="health report plus actionable fix hints"
    )
    doctor.add_argument("--json", action="store_true", dest="as_json")
    import_command = commands.add_parser(
        "import", help="import an mcpServers document from a file or stdin"
    )
    import_command.add_argument("path", help="JSON file to import, or - for stdin")
    import_command.add_argument(
        "--on-conflict",
        choices=sorted(IMPORT_CONFLICT_MODES),
        default="fail",
        help="what to do when a name is already registered (default: fail)",
    )
    import_command.add_argument(
        "--trust",
        choices=["local", "untrusted"],
        default="untrusted",
        help="starting trust for new entries (default: untrusted)",
    )
    import_command.add_argument("--json", action="store_true", dest="as_json")
    sync = commands.add_parser("sync")
    sync.add_argument("root", nargs="?", default=None)
    add = commands.add_parser("add")
    add.add_argument("name")
    add.add_argument("executable")
    add.add_argument("arguments", nargs="*")
    remove = commands.add_parser("remove")
    remove.add_argument("name")
    for verb in ("enable", "disable"):
        command = commands.add_parser(verb, help=f"{verb} a registered server")
        command.add_argument("name")
        command.add_argument("--json", action="store_true", dest="as_json")
    trust = commands.add_parser("trust", help="set a server's trust level")
    trust.add_argument("name")
    trust.add_argument("level", choices=sorted(TRUST_LEVELS))
    trust.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    settings = load_settings()
    # health/validate are pure reads and report corruption as a
    # status instead of raising; they never launch a server.
    if args.command in ("health", "validate", "doctor"):
        from bethy.mcp.health import (
            doctor_hints,
            registry_health,
            validate_registry_file,
        )

        if args.command == "validate":
            result = validate_registry_file(settings)
            if args.as_json:
                print(json.dumps(result, indent=2))
            elif result["valid"]:
                state = "valid" if result["present"] else "absent (empty catalog)"
                print(f"Registry {state}: {result['path']}")
            else:
                for issue in result["issues"]:
                    print(f"invalid: {issue}", file=sys.stderr)
            if not result["valid"]:
                raise SystemExit(1)
            return
        report = registry_health(settings)
        if args.command == "doctor":
            report = {**report, "hints": doctor_hints(report)}
        if args.as_json:
            print(json.dumps(report, indent=2))
        else:
            print(f"Registry health: {report['status']} ({report['registry_path']})")
            if "error" in report:
                print(f"error: {report['error']}", file=sys.stderr)
            for server in report["servers"]:
                line = (
                    f"{server['name']}: {server['status']} "
                    f"[{server['transport']}, trust={server['trust']}] "
                    f"{server['command']}"
                )
                print(line)
                for issue in server["issues"]:
                    print(f"  issue: {issue}", file=sys.stderr)
            if not report["servers"] and "error" not in report:
                print("No MCP servers registered")
            for hint in report.get("hints", []):
                print(f"hint: {hint}")
        if report["status"] == "error":
            raise SystemExit(1)
        return
    try:
        if args.command == "sync":
            root = Path(args.root) if args.root else _default_integrations_root()
            if not root.is_absolute():
                root = REPO_ROOT / root
            if shutil.which("mise") is None and shutil.which("node") is None:
                print(
                    "Skipped: no mise or node runtime found on PATH.",
                    file=sys.stderr,
                )
            found = sync_integrations(root, settings)
            print("Registered: " + (", ".join(found) or "none"))
            return
        if args.command == "import":
            if args.path == "-":
                raw = sys.stdin.buffer.read(MAX_REGISTRY_BYTES + 1)
            else:
                source = Path(args.path).expanduser()
                if not source.is_file():
                    raise RegistryError(f"import file {source} does not exist")
                if source.stat().st_size > MAX_REGISTRY_BYTES:
                    raise RegistryError(
                        f"import file exceeds the "
                        f"{MAX_REGISTRY_BYTES}-byte limit"
                    )
                raw = source.read_bytes()
            if len(raw) > MAX_REGISTRY_BYTES:
                raise RegistryError(
                    f"import input exceeds the {MAX_REGISTRY_BYTES}-byte limit"
                )
            try:
                document = loads_strict_json(raw.decode("utf-8"))
            except ValueError as error:
                raise RegistryError(
                    f"import input is not valid JSON ({error})"
                ) from error
            result = import_registry(
                document,
                settings,
                on_conflict=args.on_conflict,
                trust=args.trust,
            )
            if args.as_json:
                print(json.dumps(result, indent=2))
            else:
                for verb in ("added", "replaced", "skipped"):
                    if result[verb]:
                        print(f"{verb.capitalize()}: {', '.join(result[verb])}")
                if not any(result.values()):
                    print("Nothing to import")
                if result["added"]:
                    print(
                        "New servers start disabled; review them, then "
                        "`bethy-registry enable NAME`."
                    )
            return
        # list and export are pure reads (B-15): they never sync or
        # otherwise write the registry.
        registry = read_registry(settings)
        servers = registry.setdefault("servers", {})
        if args.command in ("list", "show"):
            # Lazy import: query reads health, which reads this module.
            from bethy.mcp.query import get_server, search_servers

            if args.command == "show":
                summary = get_server(registry, args.name)
                if summary is None:
                    if args.as_json:
                        print(
                            json.dumps(
                                {
                                    "error": f"server '{args.name}' is not registered",
                                    "code": "not_found",
                                }
                            ),
                            file=sys.stderr,
                        )
                        raise SystemExit(1)
                    parser.error(f"server '{args.name}' is not registered")
                if args.full:
                    summary = {**summary, "args": servers[args.name].get("args", [])}
                if args.as_json:
                    print(json.dumps(summary, indent=2))
                else:
                    state = "enabled" if summary["enabled"] else "disabled"
                    print(
                        f"{summary['name']}: {state} "
                        f"[{summary['transport']}, trust={summary['trust']}] "
                        f"{summary['command']}"
                    )
                    if summary["description"]:
                        print(f"  {summary['description']}")
                    if summary["tools"]:
                        print(f"  tools: {', '.join(summary['tools'])}")
                    if summary["requires_env"]:
                        print(
                            "  requires_env: "
                            + ", ".join(summary["requires_env"])
                            + " (names only; values stay in the environment)"
                        )
                    if args.full:
                        print(f"  args: {json.dumps(summary['args'])}")
                return
            results = search_servers(
                registry,
                query=args.search,
                enabled=args.enabled,
                trust=args.trust,
                tool=args.tool,
                requires_env=args.requires_env,
            )
            if args.as_json:
                payload = (
                    {"servers": results, "count": len(results)}
                    if args.details
                    else {
                        "servers": [result["name"] for result in results],
                        "count": len(results),
                    }
                )
                print(json.dumps(payload, indent=2))
            elif args.details:
                for result in results:
                    state = "enabled" if result["enabled"] else "disabled"
                    print(
                        f"{result['name']}: {state} "
                        f"[trust={result['trust']}] {result['command']}"
                    )
                if not results:
                    print("No MCP servers match")
            else:
                filtered = any(
                    value is not None
                    for value in (
                        args.search,
                        args.enabled,
                        args.trust,
                        args.tool,
                        args.requires_env,
                    )
                )
                print(
                    "\n".join(result["name"] for result in results)
                    or ("No MCP servers match" if filtered else "No MCP servers registered")
                )
        elif args.command == "export":
            if args.output:
                written = write_export(
                    Path(args.output), registry, force=args.force
                )
                print(f"Exported {len(servers)} server(s) to {written}")
            else:
                print(json.dumps(export_registry(registry), indent=2))
        elif args.command == "add":
            add_server(
                args.name, Path(args.executable), args.arguments, settings
            )
        elif args.command in ("enable", "disable"):
            result = set_enabled(
                args.name, args.command == "enable", settings
            )
            if args.as_json:
                print(json.dumps(result, indent=2))
            else:
                state = "enabled" if result["enabled"] else "disabled"
                suffix = "" if result["changed"] else " (already)"
                print(f"{result['name']}: {state}{suffix}")
        elif args.command == "trust":
            result = set_trust(args.name, args.level, settings)
            if args.as_json:
                print(json.dumps(result, indent=2))
            else:
                suffix = "" if result["changed"] else " (already)"
                print(f"{result['name']}: trust={result['trust']}{suffix}")
        elif args.command == "remove":
            remove_server(args.name, settings)
    except RegistryError as error:
        if getattr(args, "as_json", False):
            # Machine-readable error for the UI/scripts; the human
            # form below stays byte-stable for existing callers.
            print(
                json.dumps({"error": str(error), "code": error.code}),
                file=sys.stderr,
            )
            raise SystemExit(1) from error
        raise SystemExit(f"error: {error}") from error


if __name__ == "__main__":
    main()
