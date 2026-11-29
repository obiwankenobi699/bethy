"""BETHY setup: verify prerequisites, then run the named build steps.

Usage (unchanged):
    python scripts/setup.py [--bridge]
    python scripts/setup.py --check     # dry-run: verify prerequisites only

The step implementations live in scripts/build_steps.py; this file is
the CLI and the step runner (S-08). Every step is named, the report at
the end lists each step as ok / skipped / warning / failed, and a
failure message names the step that failed. Required steps (Python
environment, Rust router) abort setup when they fail; the Pomerado
step is optional, so its failure is recorded as a warning and setup
completes with a working core (B-20). All steps are idempotent:
re-running setup preserves the existing .env — in particular
BETHY_SECRET_KEY — plus sites.json and the bridge store.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_steps


class Step:
    """One named setup step. Optional steps warn instead of aborting."""

    def __init__(self, name: str, action: Callable[[], object], optional: bool = False):
        self.name = name
        self.action = action
        self.optional = optional


def _pomerado_action() -> tuple[str, str]:
    status, detail = build_steps.prepare_pomerado()
    return (status, detail)


def build_plan(bridge: bool) -> list[Step]:
    steps = [
        Step("create-virtualenv", build_steps.create_virtualenv),
        Step("install-python-package", build_steps.install_python_package),
        Step("install-chromium", build_steps.install_chromium),
        Step("build-router", build_steps.prepare_rust),
        Step("build-pomerado", _pomerado_action, optional=True),
    ]
    if bridge:
        steps.append(Step("build-bridge", build_steps.prepare_bridge))
    steps.append(Step("write-config", lambda: build_steps.write_config(bridge)))
    steps.append(Step("register-mcp-servers", build_steps.register_mcp_servers))
    return steps


def run_plan(steps: list[Step]) -> tuple[list[tuple[str, str, str]], str | None]:
    """Run steps in order. Returns (report, failed_step_name).

    report entries are (step name, status, detail) with status one of
    "ok", "skipped", "warning", "failed". A required step's failure
    stops the run; an optional step's failure becomes a warning and the
    run continues.
    """
    report: list[tuple[str, str, str]] = []
    for step in steps:
        try:
            result = step.action()
        except Exception as error:
            detail = f"{type(error).__name__}: {error}"
            if step.optional:
                report.append((step.name, "warning", f"failed, continuing without it — {detail}"))
                continue
            report.append((step.name, "failed", detail))
            return report, step.name
        if isinstance(result, tuple):
            status, detail = result
            report.append((step.name, status, detail))
        else:
            report.append((step.name, "ok", str(result)))
    return report, None


def print_report(report: list[tuple[str, str, str]]) -> None:
    print("\nSetup steps:")
    for name, status, detail in report:
        print(f"  [{status}] {name} — {detail}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", action="store_true",
                        help="build the WhatsApp bridge service")
    parser.add_argument("--check", action="store_true",
                        help="dry-run: verify prerequisites and mutate nothing")
    args = parser.parse_args()

    problems = build_steps.check_prerequisites(bridge=args.bridge)
    for warning in build_steps.prerequisite_warnings():
        print(f"note: {warning}")
    if problems:
        for problem in problems:
            print(f"prerequisite failed: {problem}")
        print("Setup cannot continue; fix the prerequisites above and re-run.")
        return 1
    if args.check:
        print("Prerequisites OK (Python, Rust toolchain"
              + (", Go" if args.bridge else "") + "). Nothing was changed.")
        return 0

    report, failed = run_plan(build_plan(args.bridge))
    print_report(report)
    if failed is not None:
        print(f"\nSetup failed at step '{failed}'. Fix the cause and re-run "
              "setup; completed steps are idempotent and will be kept.")
        return 1
    print("\nSetup complete. Fill ALLOWED_NUMBER and your site profile in .env and sites.json.")
    if args.bridge:
        print("Start the bridge from data/bridge-runtime, scan the WhatsApp QR code, "
              "then run .venv/bin/bethy-bridge.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
