"""Refresh service source snapshots after local changes have been committed.

Safety contract (B-03): an update is both-services-or-neither.

- New trees are staged in a temporary directory; staging may be
  auto-deleted because it holds only fresh clones, never the only copy
  of anything.
- Before any live tree moves, it is renamed into a durable backup
  under data/service-backups/<timestamp>/ — outside every temporary
  directory, and retained after the run so a bad update can be rolled
  back by hand.
- services/upstreams.json is written last, atomically, and only after
  both trees are in place. On any failure the new trees are removed,
  the backups are renamed back, and the pins file keeps its previous
  content, so the checkout is left exactly as it was.
"""

import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "services"
BACKUPS_ROOT = ROOT / "data" / "service-backups"
UPSTREAMS = {
    "site_mcp": "https://github.com/Pomerado/pomerado.git",
    "whatsapp_bridge": "https://github.com/obiwankenobi699/whatsapp-mcp.git",
}


class UpdateError(RuntimeError):
    """The update failed and was rolled back; the message says where."""


def write_text_atomic(path: Path, text: str) -> None:
    """Write via a sibling temp file + os.replace, so readers never see
    a half-written pins file and a failed write leaves the old one."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text)
    try:
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def swap_services(staged_trees: dict[str, Path], services_dir: Path,
                  upstreams_path: Path, revisions: dict[str, dict[str, str]],
                  backup_root: Path) -> Path:
    """Swap staged trees into services_dir, both-or-neither, pins last.

    Returns the backup directory holding the previous trees. On any
    failure — including KeyboardInterrupt — the previous trees and the
    previous pins content are restored before the error propagates.
    """
    old_pins = upstreams_path.read_text() if upstreams_path.exists() else None
    backup_root.mkdir(parents=True, exist_ok=True)
    backups: dict[str, Path] = {}
    placed: list[str] = []
    try:
        for name, staged in staged_trees.items():
            destination = services_dir / name
            if destination.exists():
                backup = backup_root / name
                destination.rename(backup)
                backups[name] = backup
            staged.rename(destination)
            placed.append(name)
        write_text_atomic(upstreams_path, json.dumps(revisions, indent=2) + "\n")
    except BaseException:
        for name in placed:
            destination = services_dir / name
            if destination.exists():
                shutil.rmtree(destination)
        for name, backup in backups.items():
            backup.rename(services_dir / name)
        if old_pins is not None and (
                not upstreams_path.exists() or upstreams_path.read_text() != old_pins):
            write_text_atomic(upstreams_path, old_pins)
        raise
    return backup_root


def fetch_upstream(name: str, url: str, staging: Path) -> tuple[Path, dict[str, str]]:
    checkout = staging / f"{name}-checkout"
    subprocess.run(["git", "clone", "--depth", "1", url, str(checkout)], check=True)
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=checkout, text=True
    ).strip()
    tree = staging / name
    shutil.copytree(checkout, tree, ignore=shutil.ignore_patterns(".git"))
    return tree, {"url": url, "commit": commit}


def main() -> None:
    changes = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all", "--", "services"],
        cwd=ROOT, text=True,
    )
    if changes.strip():
        raise SystemExit("Commit or clear local service changes before updating them")

    with tempfile.TemporaryDirectory(prefix="bethy-services-", dir=ROOT) as temporary:
        staging = Path(temporary)
        staged_trees: dict[str, Path] = {}
        revisions: dict[str, dict[str, str]] = {}
        for name, url in UPSTREAMS.items():
            tree, revision = fetch_upstream(name, url, staging)
            staged_trees[name] = tree
            revisions[name] = revision
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_root = BACKUPS_ROOT / timestamp
        try:
            swap_services(staged_trees, SERVICES, SERVICES / "upstreams.json",
                          revisions, backup_root)
        except BaseException as error:
            raise SystemExit(
                f"Service update failed ({type(error).__name__}: {error}); "
                "the previous service trees and upstreams.json were restored"
            ) from error
    print(f"Service source updated. Previous trees kept in {backup_root} — "
          "delete them once the update is committed.")
    print("Review the diff, then run python scripts/setup.py --bridge.")


if __name__ == "__main__":
    main()
