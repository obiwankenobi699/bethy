"""Policy truth tests (B-06/B-07): policy.yaml may only promise what fires.

The Rust router only ever emits the tool labels ``memory.remember``,
``memory.recall``, ``memory.forget`` and ``attendance.read`` (see route()
in router/src/routing.rs), and it matches rules on the tool label alone.
These tests pin policy.yaml to that reality: no rules for tools that do
not exist, no rule fields the matcher cannot evaluate, and the default
stays ASK so an unlisted emitted tool cannot silently execute.
"""

import re
from pathlib import Path

POLICY = Path(__file__).resolve().parents[1] / "policy.yaml"

# Tool labels the router can emit, as exact names or `*`-prefix rules.
EMITTED_TOOLS = {"memory.remember", "memory.recall", "memory.forget", "attendance.read"}

# Tools/rules that were listed before the cleanup but can never fire:
# no router route emits them and no feature behind them exists.
DEAD_TOOLS = ("reminders.", "pomerado.", "whatsapp.send", "payments.")


def _policy_text() -> str:
    return POLICY.read_text()


def _rule_tools() -> list[str]:
    return re.findall(r'\{\s*tool:\s*"([^"]+)"', _policy_text())


def test_default_is_ask():
    assert re.search(r"^default:\s*ASK\s*$", _policy_text(), re.M)


def test_every_rule_matches_an_emitted_tool():
    tools = _rule_tools()
    assert tools, "policy.yaml must contain at least one rule"
    for tool in tools:
        if tool.endswith("*"):
            prefix = tool[:-1]
            assert any(emitted.startswith(prefix) for emitted in EMITTED_TOOLS), tool
        else:
            assert tool in EMITTED_TOOLS, tool


def test_no_dead_rules_are_listed_as_active():
    rules_section = _policy_text().split("rules:", 1)[1]
    rule_lines = [line for line in rules_section.splitlines() if "tool:" in line]
    for line in rule_lines:
        for dead in DEAD_TOOLS:
            assert dead not in line, line


def test_rules_use_no_unmatchable_fields():
    # The matcher evaluates the tool label only; authority/to fields in a
    # rule could never match (B-06) and must not reappear as if they work.
    rules_section = _policy_text().split("rules:", 1)[1]
    for line in rules_section.splitlines():
        if "tool:" in line:
            assert "authority:" not in line, line
            assert "to:" not in line, line
