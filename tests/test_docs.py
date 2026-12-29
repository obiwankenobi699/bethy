"""Docs consistency (Piece 14): the docs must name the system that exists.

README.md is the user manual and docs/ARCHITECTURE.md is the single
source of truth. These tests pin the load-bearing names — console
scripts, canonical modules, the history move — so a future rename
that forgets the docs fails here instead of misleading a reader.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_names_the_real_console_scripts():
    readme = (ROOT / "README.md").read_text()
    for script in ("bethy-bridge", "bethy-credentials", "bethy-registry"):
        assert f".venv/bin/{script}" in readme
    # The Cloud API server is started with the bare `bethy` script.
    assert ".venv/bin/bethy\n" in readme


def test_readme_expands_the_acronym_and_points_at_architecture():
    readme = (ROOT / "README.md").read_text()
    assert "Bot for Everyday Tasks, Helping You" in readme
    assert "docs/ARCHITECTURE.md" in readme


def test_architecture_doc_names_the_real_modules():
    architecture = (ROOT / "docs" / "ARCHITECTURE.md").read_text()
    for name in (
        "bethy/transports/cloud_api.py",
        "bethy/transports/bridge_reader.py",
        "bethy/transports/pipeline.py",
        "bethy/dispatch.py",
        "bethy/policy_client.py",
        "bethy/store/",
        "bethy/attendance.py",
        "bethy/mcp/server.py",
        "bethy/mcp/registry.py",
        "scripts/build_steps.py",
        "scripts/update_services.py",
        "bethy-router",
        "memory.*",
        "attendance.read",
        "apps/web/",
        "bethy/ui_api.py",
        "bethy/ui_status.py",
        "bethy-ui-api",
    ):
        assert name in architecture, name


def test_design_study_moved_to_history():
    assert not (ROOT / "REPORT_AND_HERMES_VERDICT.md").exists()
    history = ROOT / "docs" / "history" / "2026-11-26-hermes-design-study.md"
    assert history.is_file()
    assert history.read_text().strip()


def test_agents_guide_matches_reality():
    agents = (ROOT / "AGENTS.md").read_text()
    # Setup goes through setup.py, tests exist and run with pytest,
    # policy.yaml is described as the live policy it is.
    assert "python scripts/setup.py" in agents
    assert "python -m pytest" in agents
    assert "active runtime policy" in agents
    assert "No test framework" not in agents
    # The local dashboard exists now: AGENTS.md must point at it and
    # keep its loopback-only, out-of-message-path constraints.
    assert "apps/web" in agents
    assert "bethy-ui-api" in agents
    assert "loopback" in agents.lower()
    assert (ROOT / "apps" / "web" / "package.json").is_file()


def test_architecture_doc_describes_dashboard_as_present_not_planned():
    architecture = (ROOT / "docs" / "ARCHITECTURE.md").read_text()
    assert "## Local dashboard" in architecture
    assert "planned" not in architecture.lower()
    # The read-only decision is recorded where a reader will find it.
    assert "Mutations stay off the dashboard" in architecture
