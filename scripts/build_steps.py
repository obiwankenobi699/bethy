"""Named build steps for BETHY setup, split out of scripts/setup.py (S-08).

scripts/setup.py is only the CLI and the step runner: it runs the steps
defined here in order, prints a per-step report, and names the step in
every failure. Each function here is one step, named for what it does,
and is idempotent — re-running setup preserves an existing .env (in
particular BETHY_SECRET_KEY), sites.json, and bridge store.

Prerequisites are verified by check_prerequisites() before anything is
mutated. The Pomerado step is optional by design (B-20): it reports
"skipped" when no suitable Node exists, and the runner records a build
failure as a warning instead of aborting setup — Pomerado is only
needed to mint new website integrations, never for attendance or
memory. Core steps (venv, Rust router) are required: their failure is a
hard error naming the step.
"""

import base64
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VENDORED_BRIDGE = ROOT / "services" / "whatsapp_bridge"
BRIDGE_SOURCE = VENDORED_BRIDGE / "whatsapp-bridge"
BRIDGE_RUNTIME = ROOT / "data" / "bridge-runtime"
POMERADO = ROOT / "services" / "site_mcp"

MIN_PYTHON = (3, 11)
MIN_NODE = (24, 21)
RUST_TOOLCHAIN = "1.91.1"
NODE_PACKAGE = "node@24.21.0"


class StepError(RuntimeError):
    """A required setup step failed; the message names the cause."""


def run(*args: str, cwd: Path = ROOT) -> None:
    subprocess.run(args, cwd=cwd, check=True)


# ---------------------------------------------------------------------------
# Prerequisite checks (dry-run; mutate nothing)
# ---------------------------------------------------------------------------

def python_version_ok(version: tuple[int, ...] = sys.version_info) -> bool:
    return tuple(version[:2]) >= MIN_PYTHON


def parse_node_version(text: str) -> tuple[int, int, int] | None:
    match = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?", text.strip())
    if match is None:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def node_version_ok(text: str) -> bool:
    """True when a `node --version` string meets the 24.21+ requirement (B-34).

    The old gate accepted any v24.x, so Node 24.0–24.20 passed setup and
    failed later against Pomerado's actual requirement.
    """
    parsed = parse_node_version(text)
    return parsed is not None and parsed[:2] >= MIN_NODE


def check_prerequisites(bridge: bool = False) -> list[str]:
    """Return a list of blocking problems; an empty list means setup may run.

    Node is deliberately not a blocker: without it the Pomerado step is
    skipped with a warning, and the core system still works.
    """
    problems: list[str] = []
    if not python_version_ok():
        problems.append(
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required; "
            f"this interpreter is {sys.version.split()[0]}"
        )
    if not shutil.which("cargo") and not shutil.which("mise"):
        problems.append(
            "Rust toolchain not found: install cargo, or mise "
            f"(setup installs rust@{RUST_TOOLCHAIN} through mise)"
        )
    if bridge and not shutil.which("go") and not shutil.which("mise"):
        problems.append(
            "Go toolchain not found: install go, or mise "
            "(needed only for --bridge)"
        )
    return problems


def prerequisite_warnings() -> list[str]:
    """Non-blocking observations reported alongside the dry-run checks."""
    warnings: list[str] = []
    if not shutil.which("mise") and not shutil.which("node"):
        warnings.append("Node not found: the optional Pomerado step will be skipped")
    elif not shutil.which("mise"):
        try:
            version = subprocess.check_output(["node", "--version"], text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            version = ""
        if not node_version_ok(version):
            warnings.append(
                f"Node {version or 'unknown'} is below 24.21+: "
                "the optional Pomerado step will be skipped"
            )
    return warnings


# ---------------------------------------------------------------------------
# Python environment steps
# ---------------------------------------------------------------------------

def create_virtualenv() -> str:
    venv = ROOT / ".venv"
    if (venv / "bin" / "python").exists():
        return "already exists, kept"
    uv = shutil.which("uv")
    if uv:
        run(uv, "venv", str(venv))
    else:
        run(sys.executable, "-m", "venv", str(venv))
    return "created .venv"


def install_python_package() -> str:
    venv_python = ROOT / ".venv" / "bin" / "python"
    uv = shutil.which("uv")
    if uv:
        run(uv, "pip", "install", "--python", str(venv_python), "-e", str(ROOT))
    else:
        run(str(venv_python), "-m", "pip", "install", "-e", str(ROOT))
    return "bethy installed editable into .venv"


def install_chromium() -> str:
    venv_python = ROOT / ".venv" / "bin" / "python"
    run(str(venv_python), "-m", "playwright", "install", "chromium")
    return "Playwright Chromium installed"


# ---------------------------------------------------------------------------
# Rust router step (required — BETHY cannot route without it)
# ---------------------------------------------------------------------------

def prepare_rust() -> str:
    manifest = ROOT / "router" / "Cargo.toml"
    mise = shutil.which("mise")
    if mise:
        run(mise, "install", f"rust@{RUST_TOOLCHAIN}")
        run(mise, "exec", f"rust@{RUST_TOOLCHAIN}", "--", "cargo", "build",
            "--release", "--manifest-path", str(manifest))
    else:
        cargo = shutil.which("cargo")
        if not cargo:
            raise StepError("Rust/Cargo is required to run BETHY")
        run(cargo, "build", "--release", "--manifest-path", str(manifest))
    return "router/target/release/bethy-router built"


# ---------------------------------------------------------------------------
# Pomerado step (optional — warn/skip, never fatal; B-20)
# ---------------------------------------------------------------------------

def prepare_pomerado() -> tuple[str, str]:
    """Build the Pomerado site_mcp tree. Returns (status, detail).

    status is "done" or "skipped". A build failure raises; the setup
    runner downgrades it to a warning because Pomerado is optional.
    """
    mise = shutil.which("mise")
    if not mise and not shutil.which("node"):
        return ("skipped", "Node 24.21+ is not installed")
    if not mise:
        version = subprocess.check_output(["node", "--version"], text=True).strip()
        if not node_version_ok(version):
            return ("skipped", f"Node {version} is below 24.21+; install Node 24.21+ or mise")
    if not (POMERADO / "package.json").is_file():
        raise StepError("Missing services/site_mcp/package.json")
    corepack_home = ROOT / "data" / "corepack"
    corepack_home.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ, COREPACK_HOME=str(corepack_home))
    prefix = [mise, "exec", NODE_PACKAGE, "--"] if mise else []
    for command in (("install", "--frozen-lockfile"), ("build",),
                    ("exec", "playwright", "install", "chromium")):
        subprocess.run([*prefix, "corepack", "pnpm", *command], cwd=POMERADO,
                       env=environment, check=True)
    return ("done", "services/site_mcp built")


# ---------------------------------------------------------------------------
# Go bridge step (only with --bridge)
# ---------------------------------------------------------------------------

def copy_bridge_source(source: Path, build_dir: Path) -> None:
    """Copy the FULL vendored bridge source tree into the build directory.

    The old build copied only top-level *.go files plus go.mod/go.sum
    (B-35): if upstream grows a subpackage, an embed asset, or another
    build input, that assumed file set is silently incomplete. Copy
    everything except the runtime store/ directory and build output.
    """
    def ignore(_directory: str, names: list[str]) -> set[str]:
        return {name for name in names
                if name == "store" or name == "bethy-whatsapp-bridge"}

    shutil.copytree(source, build_dir, ignore=ignore)


def prepare_bridge() -> str:
    import tempfile

    source_main = BRIDGE_SOURCE / "main.go"
    if not source_main.is_file():
        raise StepError("Missing services/whatsapp_bridge/whatsapp-bridge/main.go")
    old = 'serverAddr := fmt.Sprintf(":%d", port)'
    new = 'serverAddr := fmt.Sprintf("127.0.0.1:%d", port)'
    BRIDGE_RUNTIME.mkdir(parents=True, exist_ok=True)
    version = re.search(r"(?m)^go (\d+\.\d+(?:\.\d+)?)$",
                        (BRIDGE_SOURCE / "go.mod").read_text())
    if version is None:
        raise StepError("Cannot determine the vendored bridge's Go version")
    with tempfile.TemporaryDirectory(dir=ROOT / "data") as temporary:
        build_dir = Path(temporary) / "whatsapp-bridge"
        copy_bridge_source(BRIDGE_SOURCE, build_dir)
        build_source = build_dir / "main.go"
        build_code = build_source.read_text()
        if old in build_code:
            build_source.write_text(build_code.replace(old, new, 1))
        elif new not in build_code:
            raise StepError("Bridge listen address changed upstream; review before building")
        binary = str(BRIDGE_RUNTIME / "bethy-whatsapp-bridge")
        mise = shutil.which("mise")
        if mise:
            run(mise, "install", "go@" + version.group(1))
            run(mise, "exec", "go@" + version.group(1), "--", "go", "build",
                "-o", binary, ".", cwd=build_dir)
        else:
            go = shutil.which("go")
            if not go:
                raise StepError("Go is required to build the WhatsApp bridge")
            run(go, "build", "-o", binary, ".", cwd=build_dir)
    return "data/bridge-runtime/bethy-whatsapp-bridge built"


# ---------------------------------------------------------------------------
# Configuration + registry steps
# ---------------------------------------------------------------------------

def add_config(path: Path, values: dict[str, str]) -> None:
    """Write values into .env without overwriting non-empty existing ones.

    This is the invariant behind "setup preserves existing credentials":
    a name already set to a non-empty value — above all BETHY_SECRET_KEY —
    is never replaced on a re-run. Empty values and the placeholder
    bridge-DB paths from older setups are filled in.
    """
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


def write_config(bridge: bool = False) -> str:
    values = {"BETHY_SECRET_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode()}
    if bridge:
        old_store = ROOT / "data" / "whatsapp-mcp" / "whatsapp-bridge" / "store"
        new_store = BRIDGE_RUNTIME / "store"
        if old_store.is_dir() and not new_store.exists():
            shutil.copytree(old_store, new_store)
        values["WHATSAPP_BRIDGE_DB"] = str(BRIDGE_RUNTIME / "store" / "messages.db")
    add_config(ROOT / ".env", values)
    sites = ROOT / "sites.json"
    if not sites.exists():
        shutil.copyfile(ROOT / "sites.example.json", sites)
        sites.chmod(0o600)
        return ".env updated (existing values preserved); sites.json created from the example"
    return ".env updated (existing values preserved); sites.json kept"


def register_mcp_servers() -> str:
    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from bethy.mcp.registry import register_builtin, register_pomerado, sync_integrations

    register_builtin(ROOT / ".venv" / "bin" / "python")
    register_pomerado(POMERADO, ROOT / "integrations")
    sync_integrations(ROOT / "integrations")
    return "built-in and Pomerado MCP servers registered"
