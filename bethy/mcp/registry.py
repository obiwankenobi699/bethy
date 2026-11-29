"""Local catalog of MCP servers BETHY can launch on demand."""

import argparse
import json
import os
import shutil
from pathlib import Path

from bethy.config import Settings, load_settings


def registry_path(settings: Settings | None = None) -> Path:
    settings = settings if settings is not None else load_settings()
    return settings.data_dir / "mcp_registry.json"


def read_registry(settings: Settings | None = None) -> dict:
    path = registry_path(settings)
    if not path.exists():
        return {"servers": {}}
    return json.loads(path.read_text())


def write_registry(registry: dict, settings: Settings | None = None) -> None:
    path = registry_path(settings)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(registry, indent=2) + "\n")
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def register_builtin(python: Path, settings: Settings | None = None) -> None:
    registry = read_registry(settings)
    registry.setdefault("servers", {})["bethy"] = {
        "command": str(python.absolute()),
        "args": ["-m", "bethy.mcp.server"],
        "transport": "stdio",
        "tools": ["list_sites", "check_attendance", "recall_memory"],
    }
    write_registry(registry, settings)


def register_pomerado(source: Path, root: Path, settings: Settings | None = None) -> bool:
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
    }
    write_registry(registry, settings)
    return True


def sync_integrations(root: Path, settings: Settings | None = None) -> list[str]:
    """Add published Pomerado integrations from the local integrations folder."""
    registry = read_registry(settings)
    servers = registry.setdefault("servers", {})
    found = []
    mise = shutil.which("mise")
    node = shutil.which("node") or "node"
    if root.is_dir():
        for launcher in sorted(root.glob("*/mcp.mjs")):
            name = launcher.parent.name
            if not name.isidentifier() or not (launcher.parent / "mcp.json").is_file():
                continue
            servers[name] = {
                "command": mise or node,
                "args": (["exec", "node@24.21.0", "--", node] if mise else [])
                + [str(launcher.resolve())],
                "transport": "stdio",
                "source": "pomerado",
            }
            found.append(name)
    write_registry(registry, settings)
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage BETHY's local MCP catalog")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("export")
    sync = commands.add_parser("sync")
    sync.add_argument("root", nargs="?", default="integrations")
    add = commands.add_parser("add")
    add.add_argument("name")
    add.add_argument("executable")
    add.add_argument("arguments", nargs="*")
    remove = commands.add_parser("remove")
    remove.add_argument("name")
    args = parser.parse_args()
    settings = load_settings()
    if args.command in {"list", "export"}:
        sync_integrations(Path("integrations"), settings)
    registry = read_registry(settings)
    servers = registry.setdefault("servers", {})
    if args.command == "list":
        print("\n".join(sorted(servers)) or "No MCP servers registered")
    elif args.command == "export":
        print(json.dumps({"mcpServers": {
            name: {"command": entry["command"], "args": entry.get("args", [])}
            for name, entry in servers.items()
        }}, indent=2))
    elif args.command == "sync":
        print("Registered: " + (", ".join(sync_integrations(Path(args.root), settings)) or "none"))
    elif args.command == "add":
        if not args.name.isidentifier() or args.name == "bethy":
            parser.error("choose a simple name other than bethy")
        executable = Path(args.executable).expanduser().resolve()
        if not executable.is_file() or not os.access(executable, os.X_OK):
            parser.error("executable must be an existing local program")
        servers[args.name] = {
            "command": str(executable), "args": args.arguments, "transport": "stdio"
        }
        write_registry(registry, settings)
    elif args.command == "remove":
        if args.name == "bethy":
            parser.error("the built-in BETHY server cannot be removed")
        if servers.pop(args.name, None) is None:
            parser.error("server not found")
        write_registry(registry, settings)


if __name__ == "__main__":
    main()
