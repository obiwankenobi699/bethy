"""Prepare local BETHY dependencies, configuration, registry, and bridge."""

import argparse
import base64
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FORK = ROOT / "data" / "whatsapp-mcp"
BRIDGE = FORK / "whatsapp-bridge"
FORK_URL = "https://github.com/obiwankenobi699/whatsapp-mcp.git"


def run(*args: str, cwd: Path = ROOT) -> None:
    subprocess.run(args, cwd=cwd, check=True)


def add_config(path: Path, values: dict[str, str]) -> None:
    original = path.read_text() if path.exists() else (ROOT / ".env.example").read_text()
    lines = original.splitlines()
    names = {line.split("=", 1)[0] for line in lines if "=" in line}
    for name, value in values.items():
        for index, line in enumerate(lines):
            if line.startswith(name + "=") and (not line.partition("=")[2]
                    or line.endswith("/path/to/whatsapp-mcp/whatsapp-bridge/store/messages.db")):
                lines[index] = f"{name}={value}"
                break
        else:
            if name not in names:
                lines.append(f"{name}={value}")
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)


def prepare_bridge() -> None:
    if not FORK.exists():
        run("git", "clone", "--depth", "1", FORK_URL, str(FORK))
    source = BRIDGE / "main.go"
    if not source.is_file():
        raise RuntimeError("The fork has no whatsapp-bridge/main.go")
    old = 'serverAddr := fmt.Sprintf(":%d", port)'
    new = 'serverAddr := fmt.Sprintf("127.0.0.1:%d", port)'
    code = source.read_text()
    if old in code:
        source.write_text(code.replace(old, new, 1))
    elif new not in code:
        raise RuntimeError("Bridge listen address changed upstream; review before building")
    mise = shutil.which("mise")
    if mise:
        run(mise, "install", "go@1.24.1")
        run(mise, "exec", "go@1.24.1", "--", "go", "build", "-o", "bethy-whatsapp-bridge", ".", cwd=BRIDGE)
    else:
        go = shutil.which("go")
        if not go:
            raise RuntimeError("Go 1.24.1 is required; install Go or mise, then rerun setup")
        run(go, "build", "-o", "bethy-whatsapp-bridge", ".", cwd=BRIDGE)


def prepare_pomerado() -> None:
    npx = shutil.which("npx")
    if not npx:
        print("Pomerado skipped: Node and npx are not installed")
        return
    mise = shutil.which("mise")
    prefix = [mise, "exec", "node@24.21.0", "--", npx] if mise else [npx]
    if not mise:
        version = subprocess.check_output(["node", "--version"], text=True).strip()
        if not version.startswith("v24."):
            print("Pomerado skipped: install Node 24.21+ or mise")
            return
    run(*prefix, "-y", "-p", "pomerado", "pomerado-mcp", "--help")
    run(*prefix, "-y", "-p", "pomerado", "playwright", "install", "chromium")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", action="store_true", help="clone and build the owner's WhatsApp fork")
    args = parser.parse_args()
    venv = ROOT / ".venv"
    uv = shutil.which("uv")
    if uv:
        if not (venv / "bin" / "python").exists():
            run(uv, "venv", str(venv))
        run(uv, "pip", "install", "--python", str(venv / "bin" / "python"), "-e", str(ROOT))
    else:
        if not (venv / "bin" / "python").exists():
            run(sys.executable, "-m", "venv", str(venv))
        run(str(venv / "bin" / "python"), "-m", "pip", "install", "-e", str(ROOT))
    run(str(venv / "bin" / "python"), "-m", "playwright", "install", "chromium")
    prepare_pomerado()
    env_path = ROOT / ".env"
    values = {"BETHY_SECRET_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode()}
    if args.bridge:
        prepare_bridge()
        values["WHATSAPP_BRIDGE_DB"] = str(BRIDGE / "store" / "messages.db")
    add_config(env_path, values)
    sites = ROOT / "sites.json"
    if not sites.exists():
        shutil.copyfile(ROOT / "sites.example.json", sites)
        sites.chmod(0o600)
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    from bethy.registry import register_builtin, register_pomerado, sync_integrations

    register_builtin(venv / "bin" / "python")
    register_pomerado(ROOT / "integrations")
    sync_integrations(ROOT / "integrations")
    print("Setup complete. Fill ALLOWED_NUMBER and your site profile in .env and sites.json.")
    if args.bridge:
        print("Start the bridge in its folder, scan the WhatsApp QR code, then run .venv/bin/bethy-bridge.")


if __name__ == "__main__":
    main()
