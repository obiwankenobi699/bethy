"""Piece 13: setup steps and the service updater's both-or-neither swap.

The updater tests are the B-03 drills: a failed update must leave the
live service trees byte-identical, the pins file untouched, and the
backup of the previous trees must live outside the (auto-deleted)
staging directory. Setup tests pin the B-20/B-34/B-35 fixes: the
24.21+ Node gate, the full-tree bridge copy, per-step reporting, and
the re-run invariant that .env's BETHY_SECRET_KEY is preserved.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build_steps = _load("build_steps", "scripts/build_steps.py")
setup = _load("bethy_setup", "scripts/setup.py")
updater = _load("update_services", "scripts/update_services.py")


def _tree(root: Path, files: dict[str, str]) -> Path:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return root


def _snapshot(root: Path) -> dict[str, str]:
    return {str(path.relative_to(root)): path.read_text()
            for path in sorted(root.rglob("*")) if path.is_file()}


def _services(tmp_path: Path):
    services = tmp_path / "services"
    _tree(services / "site_mcp", {"app.txt": "old site_mcp\n"})
    _tree(services / "whatsapp_bridge", {"bridge.txt": "old bridge\n"})
    pins = services / "upstreams.json"
    pins.write_text('{"site_mcp": {"commit": "old"}}\n')
    return services, pins


def _staged(tmp_path: Path, names=("site_mcp", "whatsapp_bridge")):
    staging = tmp_path / "staging"
    trees = {}
    for name in names:
        trees[name] = _tree(staging / name, {"new.txt": f"new {name}\n"})
    revisions = {name: {"url": f"https://example.invalid/{name}",
                        "commit": f"new-{name}"} for name in names}
    return trees, revisions


# ---------------------------------------------------------------------------
# Updater: B-03
# ---------------------------------------------------------------------------

def test_successful_update_swaps_both_trees_writes_pins_and_keeps_backup(tmp_path):
    services, pins = _services(tmp_path)
    trees, revisions = _staged(tmp_path)
    backup_root = tmp_path / "backups" / "t1"

    returned = updater.swap_services(trees, services, pins, revisions, backup_root)

    assert returned == backup_root
    assert (services / "site_mcp" / "new.txt").read_text() == "new site_mcp\n"
    assert (services / "whatsapp_bridge" / "new.txt").read_text() == "new whatsapp_bridge\n"
    assert not (services / "site_mcp" / "app.txt").exists()
    import json
    assert json.loads(pins.read_text()) == revisions
    # The previous trees survive in the durable backup location.
    assert (backup_root / "site_mcp" / "app.txt").read_text() == "old site_mcp\n"
    assert (backup_root / "whatsapp_bridge" / "bridge.txt").read_text() == "old bridge\n"


def test_backup_survives_after_staging_directory_is_deleted(tmp_path):
    import shutil

    services, pins = _services(tmp_path)
    trees, revisions = _staged(tmp_path)
    backup_root = tmp_path / "data" / "service-backups" / "t1"
    updater.swap_services(trees, services, pins, revisions, backup_root)

    shutil.rmtree(tmp_path / "staging")  # the TemporaryDirectory going away
    assert (backup_root / "site_mcp" / "app.txt").read_text() == "old site_mcp\n"


def test_failed_second_swap_restores_both_trees_and_pins(tmp_path):
    services, pins = _services(tmp_path)
    before_site = _snapshot(services / "site_mcp")
    before_bridge = _snapshot(services / "whatsapp_bridge")
    before_pins = pins.read_text()
    trees, revisions = _staged(tmp_path, names=("site_mcp",))
    trees["whatsapp_bridge"] = tmp_path / "staging" / "missing-tree"  # rename will fail

    try:
        updater.swap_services(trees, services, pins, revisions,
                              tmp_path / "backups" / "t1")
    except OSError:
        pass
    else:
        raise AssertionError("swap should have failed")

    assert _snapshot(services / "site_mcp") == before_site
    assert _snapshot(services / "whatsapp_bridge") == before_bridge
    assert pins.read_text() == before_pins


def test_failed_pins_write_restores_trees(tmp_path):
    services, pins = _services(tmp_path)
    before_site = _snapshot(services / "site_mcp")
    trees, revisions = _staged(tmp_path)
    pins_as_dir = tmp_path / "pins-is-a-directory"
    pins_as_dir.mkdir()

    try:
        updater.swap_services(trees, services, pins_as_dir, revisions,
                              tmp_path / "backups" / "t1")
    except OSError:
        pass
    else:
        raise AssertionError("pins write should have failed")

    assert _snapshot(services / "site_mcp") == before_site
    assert (services / "whatsapp_bridge" / "bridge.txt").read_text() == "old bridge\n"


# ---------------------------------------------------------------------------
# Setup steps: B-34, B-35, B-20, and the .env preservation drill
# ---------------------------------------------------------------------------

def test_node_gate_requires_24_21_or_newer():
    assert build_steps.node_version_ok("v24.21.0")
    assert build_steps.node_version_ok("v24.21.1")
    assert not build_steps.node_version_ok("v24.20.9")
    assert not build_steps.node_version_ok("v24.0.0")
    assert not build_steps.node_version_ok("v22.5.0")
    assert not build_steps.node_version_ok("not-a-version")


def test_python_gate():
    assert build_steps.python_version_ok((3, 11, 0))
    assert build_steps.python_version_ok((3, 13, 1))
    assert not build_steps.python_version_ok((3, 10, 9))


def test_bridge_source_copy_is_the_full_tree_without_store(tmp_path):
    source = tmp_path / "whatsapp-bridge"
    _tree(source, {
        "main.go": "package main\n",
        "go.mod": "module bridge\n",
        "subpkg/helper.go": "package subpkg\n",
        "assets/embed.txt": "embedded\n",
        "store/messages.db": "session data",
        "bethy-whatsapp-bridge": "build output",
    })
    build_dir = tmp_path / "build"
    build_steps.copy_bridge_source(source, build_dir)

    copied = _snapshot(build_dir)
    assert copied["main.go"] == "package main\n"
    assert copied["subpkg/helper.go"] == "package subpkg\n"
    assert copied["assets/embed.txt"] == "embedded\n"
    assert "store/messages.db" not in copied
    assert "bethy-whatsapp-bridge" not in copied


def test_add_config_preserves_existing_secret_key_on_rerun(tmp_path, monkeypatch):
    monkeypatch.setattr(build_steps, "ROOT", tmp_path)
    (tmp_path / ".env.example").write_text("BETHY_SECRET_KEY=\nALLOWED_NUMBER=\n")
    env = tmp_path / ".env"
    build_steps.add_config(env, {"BETHY_SECRET_KEY": "first-key"})
    assert "BETHY_SECRET_KEY=first-key" in env.read_text()

    build_steps.add_config(env, {"BETHY_SECRET_KEY": "second-key"})
    text = env.read_text()
    assert "BETHY_SECRET_KEY=first-key" in text
    assert "second-key" not in text


def test_plan_step_names_and_order():
    names = [step.name for step in setup.build_plan(bridge=False)]
    assert names == [
        "create-virtualenv",
        "install-python-package",
        "install-chromium",
        "build-router",
        "build-pomerado",
        "write-config",
        "register-mcp-servers",
    ]
    with_bridge = [step.name for step in setup.build_plan(bridge=True)]
    assert "build-bridge" in with_bridge
    pomerado = next(s for s in setup.build_plan(bridge=False) if s.name == "build-pomerado")
    assert pomerado.optional is True


def test_run_plan_required_failure_names_the_step_and_stops():
    calls = []

    def fail():
        raise RuntimeError("boom")

    steps = [
        setup.Step("first", lambda: calls.append("first") or "fine"),
        setup.Step("build-router", fail),
        setup.Step("never", lambda: calls.append("never") or "unreached"),
    ]
    report, failed = setup.run_plan(steps)

    assert failed == "build-router"
    assert calls == ["first"]
    assert report[-1][0] == "build-router" and report[-1][1] == "failed"
    assert "boom" in report[-1][2]


def test_run_plan_optional_failure_is_a_warning_and_setup_continues():
    def fail():
        raise RuntimeError("pnpm unavailable")

    steps = [
        setup.Step("build-pomerado", fail, optional=True),
        setup.Step("write-config", lambda: "written"),
    ]
    report, failed = setup.run_plan(steps)

    assert failed is None
    assert report[0][1] == "warning" and "build-pomerado" == report[0][0]
    assert report[1] == ("write-config", "ok", "written")


def test_run_plan_records_skipped_status_from_step_result():
    steps = [setup.Step("build-pomerado", lambda: ("skipped", "no node"), optional=True)]
    report, failed = setup.run_plan(steps)
    assert failed is None
    assert report == [("build-pomerado", "skipped", "no node")]
