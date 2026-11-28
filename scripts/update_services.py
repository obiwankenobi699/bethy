"""Refresh service source snapshots after local changes have been committed."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "services"
UPSTREAMS = {
    "site_mcp": "https://github.com/Pomerado/pomerado.git",
    "whatsapp_bridge": "https://github.com/obiwankenobi699/whatsapp-mcp.git",
}


def main() -> None:
    changes = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all", "--", "services"],
        cwd=ROOT, text=True,
    )
    if changes.strip():
        raise SystemExit("Commit or clear local service changes before updating them")

    with tempfile.TemporaryDirectory(prefix="bethy-services-", dir=ROOT) as temporary:
        staging = Path(temporary)
        revisions = {}
        for name, url in UPSTREAMS.items():
            checkout = staging / f"{name}-checkout"
            subprocess.run(["git", "clone", "--depth", "1", url, str(checkout)], check=True)
            revisions[name] = {
                "url": url,
                "commit": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=checkout, text=True
                ).strip(),
            }
            shutil.copytree(checkout, staging / name, ignore=shutil.ignore_patterns(".git"))

        for name in UPSTREAMS:
            destination = SERVICES / name
            backup = staging / f"{name}-previous"
            destination.rename(backup)
            try:
                (staging / name).rename(destination)
            except OSError:
                backup.rename(destination)
                raise

        (SERVICES / "upstreams.json").write_text(json.dumps(revisions, indent=2) + "\n")
    print("Service source updated. Review the diff, then run python scripts/setup.py --bridge.")


if __name__ == "__main__":
    main()
