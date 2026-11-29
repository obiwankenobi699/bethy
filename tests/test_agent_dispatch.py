"""Dispatch tests for bethy/agent.py driven by a fake router.

The command grammar itself lives in the Rust router and is pinned by
the unit tests in orchestrator/src/main.rs (the expected grammar table
is: help; remember [fact]; recall [topic]; forget [id]; attendance only
as a command — "check attendance [site]" or "attendance [site]" — never
from merely mentioning the word). These tests pin the Python side of
that contract: how handle() reacts to the plans the grammar produces,
including the empty-argument remember/forget plans that the grammar
now emits and that were previously unreachable (B-24).
"""

import asyncio

from bethy import agent
from bethy.config import Site
from bethy.db import Store


class FakeRouter:
    """Stands in for bethy.orchestrator.Router with a fixed plan."""

    def __init__(self, plan: dict):
        self._plan = plan

    async def plan(self, text: str, sites: list[str]) -> dict:
        return dict(self._plan)


def _handle(monkeypatch, plan, text, sites=None, store=None):
    monkeypatch.setattr(agent, "router", FakeRouter(plan))
    return asyncio.run(agent.handle(text, sites or {}, store))


def _plan(action, argument="", decision="ALLOW"):
    return {"action": action, "argument": argument, "decision": decision}


def test_denied_plan_is_blocked(monkeypatch, store: Store):
    reply = _handle(monkeypatch, _plan("remember", "x", "DENY"), "remember x", store=store)
    assert reply == "This action is blocked by policy."


def test_ask_plan_reports_approval_not_configured(monkeypatch, store: Store):
    reply = _handle(monkeypatch, _plan("remember", "x", "ASK"), "remember x", store=store)
    assert reply == "This action requires approval, which is not configured yet."


def test_reply_plan_returns_the_argument(monkeypatch, store: Store):
    reply = _handle(monkeypatch, _plan("reply", "Choose a site: college"), "hi", store=store)
    assert reply == "Choose a site: college"


def test_help_plan_lists_the_commands(monkeypatch, store: Store):
    reply = _handle(monkeypatch, _plan("help"), "help", store=store)
    assert "check attendance [site]" in reply
    assert "remember <fact>" in reply
    assert "forget <memory ID>" in reply


def test_empty_remember_gets_the_length_message(monkeypatch, store: Store):
    # The grammar routes a bare "remember" here with an empty argument.
    reply = _handle(monkeypatch, _plan("remember", ""), "remember", store=store)
    assert reply == "A memory must contain 1 to 500 characters."
    assert store.recall() == []


def test_remember_saves_the_note(monkeypatch, store: Store):
    reply = _handle(
        monkeypatch, _plan("remember", "the gate closes at nine"),
        "remember the gate closes at nine", store=store,
    )
    assert reply == "Remembered as #1."
    assert [note for _, note in store.recall("gate")] == ["the gate closes at nine"]


def test_remember_refuses_secrets(monkeypatch, store: Store):
    reply = _handle(
        monkeypatch, _plan("remember", "my password is hunter2"),
        "remember my password is hunter2", store=store,
    )
    assert reply.startswith("Do not put passwords or tokens in memory.")
    assert store.recall() == []


def test_recall_returns_matching_notes(monkeypatch, store: Store):
    store.remember("college gate closes at nine")
    store.remember("gym opens at six")
    reply = _handle(monkeypatch, _plan("recall", "gate"), "recall gate", store=store)
    assert "college gate closes at nine" in reply
    assert "gym" not in reply


def test_empty_forget_gets_the_usage_message(monkeypatch, store: Store):
    reply = _handle(monkeypatch, _plan("forget", ""), "forget", store=store)
    assert reply == "Send 'forget <memory ID>'."


def test_non_numeric_forget_gets_the_usage_message(monkeypatch, store: Store):
    reply = _handle(monkeypatch, _plan("forget", "abc"), "forget abc", store=store)
    assert reply == "Send 'forget <memory ID>'."


def test_forget_existing_memory(monkeypatch, store: Store):
    number = store.remember("temporary")
    reply = _handle(monkeypatch, _plan("forget", str(number)), f"forget {number}", store=store)
    assert reply == "Forgot it."
    assert store.recall("temporary") == []


def _site(name: str = "college") -> Site:
    return Site(
        name=name,
        login_url="https://portal.example.edu/login",
        username_selector="#username",
        password_selector="#password",
        submit_selector="#submit",
        attendance_url="https://portal.example.edu/attendance",
        attendance_selector=".attendance",
    )


def test_attendance_plan_uses_the_saved_login(monkeypatch, store: Store):
    async def fake_read_attendance(site, username, password):
        assert (username, password) == ("mukul", "s3cret")
        return "92%"

    monkeypatch.setattr(agent, "get_login", lambda store_, name: ("mukul", "s3cret"))
    monkeypatch.setattr(agent, "read_attendance", fake_read_attendance)
    reply = _handle(
        monkeypatch, _plan("attendance", "college"), "check attendance college",
        sites={"college": _site()}, store=store,
    )
    assert reply == "Attendance at college:\n92%"


def test_attendance_plan_without_a_saved_login(monkeypatch, store: Store):
    monkeypatch.setattr(agent, "get_login", lambda store_, name: None)
    reply = _handle(
        monkeypatch, _plan("attendance", "college"), "check attendance college",
        sites={"college": _site()}, store=store,
    )
    assert reply.startswith("No saved login for college.")
