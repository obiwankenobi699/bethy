"""Prepare local BETHY dependencies, configuration, registry, and bridge."""

import argparse
import base64
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FORK = ROOT / "services" / "whatsapp_bridge"
BRIDGE_SOURCE = FORK / "whatsapp-bridge"
BRIDGE_RUNTIME = ROOT / "data" / "bridge-runtime"
POMERADO = ROOT / "services" / "site_mcp"


def run(*args: str, cwd: Path = ROOT) -> None:
    subprocess.run(args, cwd=cwd, check=True)


def add_config(path: Path, values: dict[str, str]) -> None:
    original = path.read_text() if path.exists() else (ROOT / ".env.example").read_text()
    lines = original.splitlines()
    names = {line.split("=", 1)[0] for line in lines if "=" in line}
    for name, value in values.items():
        for index, line in enumerate(lines):
            if line.startswith(name + "=") and (not line.partition("=")[2]
                    or line.endswith("/path/to/whatsapp-mcp/whatsapp-bridge/store/messages.db")
                    or (name == "WHATSAPP_BRIDGE_DB" and line.partition("=")[2]
                        == "data/bridge-runtime/store/messages.db")
                    or (name == "WHATSAPP_BRIDGE_DB" and line.partition("=")[2]
                        == str(BRIDGE_SOURCE / "store" / "messages.db"))):
                lines[index] = f"{name}={value}"
                break
        else:
            if name not in names:
                lines.append(f"{name}={value}")
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)


def prepare_rust() -> None:
    manifest = ROOT / "orchestrator" / "Cargo.toml"
    mise = shutil.which("mise")
    if mise:
        run(mise, "install", "rust@1.91.1")
        run(mise, "exec", "rust@1.91.1", "--", "cargo", "build", "--release",
            "--manifest-path", str(manifest))
    else:
        cargo = shutil.which("cargo")
        if not cargo:
            raise RuntimeError("Rust/Cargo is required to run BETHY")
        run(cargo, "build", "--release", "--manifest-path", str(manifest))


def prepare_bridge() -> None:
    source = BRIDGE_SOURCE / "main.go"
    if not source.is_file():
        raise RuntimeError("Missing services/whatsapp_bridge/whatsapp-bridge/main.go")
    old = 'serverAddr := fmt.Sprintf(":%d", port)'
    new = 'serverAddr := fmt.Sprintf("127.0.0.1:%d", port)'
    BRIDGE_RUNTIME.mkdir(parents=True, exist_ok=True)
    version = re.search(r"(?m)^go (\d+\.\d+(?:\.\d+)?)$", (BRIDGE_SOURCE / "go.mod").read_text())
    if version is None:
        raise RuntimeError("Cannot determine the fork's Go version")
    with tempfile.TemporaryDirectory(dir=ROOT / "data") as temporary:
        build_dir = Path(temporary)
        for source_file in (*BRIDGE_SOURCE.glob("*.go"), BRIDGE_SOURCE / "go.mod", BRIDGE_SOURCE / "go.sum"):
            shutil.copy2(source_file, build_dir / source_file.name)
        build_source = build_dir / "main.go"
        build_code = build_source.read_text()
        if old in build_code:
            build_source.write_text(build_code.replace(old, new, 1))
        elif new not in build_code:
            raise RuntimeError("Bridge listen address changed upstream; review before building")
        binary = str(BRIDGE_RUNTIME / "bethy-whatsapp-bridge")
        mise = shutil.which("mise")
        if mise:
            run(mise, "install", "go@" + version.group(1))
            run(mise, "exec", "go@" + version.group(1), "--", "go", "build", "-o",
                binary, ".", cwd=build_dir)
        else:
            go = shutil.which("go")
            if not go:
                raise RuntimeError("Go is required to build the WhatsApp fork")
            run(go, "build", "-o", binary, ".", cwd=build_dir)


def prepare_pomerado() -> None:
    mise = shutil.which("mise")
    if not mise and not shutil.which("node"):
        print("Pomerado skipped: Node 24.21+ is not installed")
        return
    if not mise:
        version = subprocess.check_output(["node", "--version"], text=True).strip()
        if not version.startswith("v24."):
            print("Pomerado skipped: install Node 24.21+ or mise")
            return
    if not (POMERADO / "package.json").is_file():
        raise RuntimeError("Missing services/site_mcp/package.json")
    corepack_home = ROOT / "data" / "corepack"
    corepack_home.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ, COREPACK_HOME=str(corepack_home))
    prefix = [mise, "exec", "node@24.21.0", "--"] if mise else []
    for command in (("install", "--frozen-lockfile"), ("build",),
                    ("exec", "playwright", "install", "chromium")):
        subprocess.run([*prefix, "corepack", "pnpm", *command], cwd=POMERADO,
                       env=environment, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", action="store_true", help="build the WhatsApp bridge service")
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
    prepare_rust()
    prepare_pomerado()
    env_path = ROOT / ".env"
    values = {"BETHY_SECRET_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode()}
    if args.bridge:
        prepare_bridge()
        old_store = ROOT / "data" / "whatsapp-mcp" / "whatsapp-bridge" / "store"
        new_store = BRIDGE_RUNTIME / "store"
        if old_store.is_dir() and not new_store.exists():
            shutil.copytree(old_store, new_store)
        values["WHATSAPP_BRIDGE_DB"] = str(BRIDGE_RUNTIME / "store" / "messages.db")
    add_config(env_path, values)
    sites = ROOT / "sites.json"
    if not sites.exists():
        shutil.copyfile(ROOT / "sites.example.json", sites)
        sites.chmod(0o600)
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    from bethy.mcp.registry import register_builtin, register_pomerado, sync_integrations

    register_builtin(venv / "bin" / "python")
    register_pomerado(POMERADO, ROOT / "integrations")
    sync_integrations(ROOT / "integrations")
    print("Setup complete. Fill ALLOWED_NUMBER and your site profile in .env and sites.json.")
    if args.bridge:
        print("Start the bridge from data/bridge-runtime, scan the WhatsApp QR code, then run .venv/bin/bethy-bridge.")


if __name__ == "__main__":
    main()
