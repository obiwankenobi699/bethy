"""Tests for the Piece 11 renames (D-1/D-2/D-3, N-01/04/05/07/08).

Canonical homes:
- dispatch:            bethy.dispatch            (was bethy.agent)
- router client:       bethy.policy_client       (was bethy.orchestrator)
- Cloud API transport: bethy.transports.cloud_api (was bethy.main + bethy.whatsapp)
- bridge reader:       bethy.transports.bridge_reader (was bethy.bridge)
- attendance reader:   bethy.attendance          (was bethy.browser)
- Rust crate:          router/ -> binary bethy-router (was orchestrator/)

The old import paths remain as thin shims; these tests pin both the
new paths and the shims so neither silently breaks, and pin the
console-script names (unchanged) against their new targets.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dispatch_is_the_canonical_home():
    from bethy import dispatch

    assert callable(dispatch.handle)
    assert callable(dispatch.handle_action)
    assert dispatch.ACTION_TOOLS == {
        "memory.remember": "memory.remember",
        "memory.recall": "memory.recall",
        "memory.forget": "memory.forget",
        "attendance.check": "attendance.read",
    }


def test_agent_shim_reexports_dispatch():
    from bethy import agent, dispatch

    assert agent.handle is dispatch.handle
    assert agent.handle_action is dispatch.handle_action
    assert agent.execute_plan is dispatch.execute_route


def test_policy_client_is_the_canonical_home():
    from bethy.policy_client import PolicyClient, policy_client

    assert callable(PolicyClient.route)
    assert callable(PolicyClient.decision_for)
    assert isinstance(policy_client, PolicyClient)
    # The router binary path follows the renamed crate.
    from bethy.policy_client import DEFAULT_BINARY

    assert DEFAULT_BINARY == ROOT / "router" / "target" / "release" / "bethy-router"


def test_orchestrator_shim_reexports_policy_client():
    from bethy import orchestrator
    from bethy.policy_client import PolicyClient, policy_client

    assert orchestrator.Router is PolicyClient
    assert orchestrator.PolicyClient is PolicyClient
    assert orchestrator.router is policy_client
    # plan() remains as an alias of route().
    assert PolicyClient.plan is PolicyClient.route


def test_cloud_api_transport_homes_and_shims():
    from bethy import bridge, main, whatsapp
    from bethy.transports import bridge_reader, cloud_api

    assert main.app is cloud_api.app
    assert main.run is cloud_api.run
    assert whatsapp.valid_signature is cloud_api.valid_signature
    assert whatsapp.send_text is cloud_api.send_text
    assert bridge.read_messages is bridge_reader.read_messages
    assert bridge.main is bridge_reader.main
    # Webhook routes are unchanged.
    paths = {route.path for route in cloud_api.app.routes}
    assert "/webhook" in paths


def test_attendance_home_and_browser_shim():
    from bethy import attendance, browser

    assert browser.read_attendance is attendance.read_attendance
    assert browser.AttendanceError is attendance.AttendanceError


def test_console_script_names_unchanged_targets_updated():
    pyproject = (ROOT / "pyproject.toml").read_text()
    section = pyproject.split("[project.scripts]", 1)[1].split("[", 1)[0]
    scripts = dict(re.findall(r'^(\S+) = "([^"]+)"$', section, flags=re.M))
    assert scripts["bethy"] == "bethy.transports.cloud_api:main"
    assert scripts["bethy-bridge"] == "bethy.transports.bridge_reader:main"
    assert scripts["bethy-credentials"] == "bethy.credentials:main"
    assert scripts["bethy-registry"] == "bethy.mcp.registry:main"
    # Every target resolves to a callable.
    import importlib

    for target in scripts.values():
        module_name, _, attribute = target.partition(":")
        assert callable(getattr(importlib.import_module(module_name), attribute)), target


def test_setup_builds_the_renamed_crate():
    # Piece 13 split the step implementations out of setup.py (S-08):
    # prepare_rust now lives in scripts/build_steps.py, and setup.py is
    # the thin runner that schedules it as the "build-router" step.
    # The guarantee is unchanged: setup builds the renamed router/
    # crate and produces the bethy-router binary.
    steps = (ROOT / "scripts" / "build_steps.py").read_text()
    assert 'ROOT / "router" / "Cargo.toml"' in steps
    assert '"orchestrator" / "Cargo.toml"' not in steps
    assert "bethy-router" in steps
    setup = (ROOT / "scripts" / "setup.py").read_text()
    assert "build_steps.prepare_rust" in setup
