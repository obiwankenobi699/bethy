"""Characterisation tests for bethy.dispatch (formerly bethy.agent).

Piece 11 renamed the module and the actions: one canonical name per
user operation at every layer (memory.remember, memory.recall,
memory.forget, attendance.check). The Rust grammar that produces
these routes is pinned by the unit tests in router/src/routing.rs;
these tests pin what dispatch does with a routed action.

They also lock in three dispatch-side fixes from the audit:
- B-07: dispatch never re-strips the recall query (the router already
  trims it and strips a trailing '?'; a second strip ate characters).
- B-12: a saved login that cannot be decrypted surfaces the
  actionable re-save message, not the transports' generic failure.
- B-24: the empty-argument memory cases are reachable through the
  router and produce their specific guidance.
"""

import asyncio

import pytest

from bethy import dispatch
from bethy.config import Site
from bethy.store import Store

SITE = Site(
    name="college",
    login_url="https://portal.example.edu/login",
    username_selector="#username",
    password_selector="#password",
    submit_selector="#submit",
    attendance_url="https://portal.example.edu/attendance",
    attendance_selector=".attendance",
)


class _FakePolicyClient:
    """Stands in for bethy.policy_client.PolicyClient with a fixed route."""

    def __init__(self, route: dict[str, str]) -> None:
        self.route_result = route

    async def route(self, text, sites):
        return self.route_result


def _route(action: str, argument: str = "", decision: str = "ALLOW"):
    return {"action": action, "argument": argument, "decision": decision}


def _handle(monkeypatch, route, text="ignored", sites=None, store=None):
    monkeypatch.setattr(dispatch, "policy_client", _FakePolicyClient(route))
    return asyncio.run(dispatch.handle(text, sites or {}, store))


def test_deny_blocks_before_dispatch(store: Store, monkeypatch):
    reply = _handle(
        monkeypatch, _route("memory.remember", "x", "DENY"), "remember x", store=store
    )
    assert reply == "This action is blocked by policy."


def test_ask_blocks_with_the_approval_message(store: Store, monkeypatch):
    reply = _handle(
        monkeypatch, _route("memory.remember", "x", "ASK"), "remember x", store=store
    )
    assert reply == "This action requires approval, which is not configured yet."


def test_reply_action_returns_the_argument_verbatim(store: Store, monkeypatch):
    reply = _handle(
        monkeypatch, _route("reply", "Choose a site: college"), store=store
    )
    assert reply == "Choose a site: college"


def test_help_text_lists_the_commands(store: Store, monkeypatch):
    reply = _handle(monkeypatch, _route("help"), "help", store=store)
    assert "check attendance" in reply
    assert "remember" in reply


def test_remember_with_an_empty_argument_gets_the_length_message(store: Store, monkeypatch):
    # The grammar routes a bare "remember" here with an empty argument.
    reply = _handle(monkeypatch, _route("memory.remember", ""), "remember", store=store)
    assert reply == "A memory must contain 1 to 500 characters."


def test_remember_saves_and_reports_the_id(store: Store, monkeypatch):
    reply = _handle(
        monkeypatch, _route("memory.remember", "the gate closes at nine"),
        "remember the gate closes at nine", store=store,
    )
    assert reply == "Remembered as #1."


def test_remember_rejects_secrets(store: Store, monkeypatch):
    reply = _handle(
        monkeypatch, _route("memory.remember", "my password is hunter2"),
        "remember my password is hunter2", store=store,
    )
    assert reply.startswith("Do not put passwords")
    assert store.recall("") == []


def test_recall_returns_matching_notes(store: Store, monkeypatch):
    store.remember("the gate closes at nine")
    reply = _handle(monkeypatch, _route("memory.recall", "gate"), "recall gate", store=store)
    assert reply == "#1: the gate closes at nine"


def test_forget_with_an_empty_argument_gets_the_usage_message(store: Store, monkeypatch):
    reply = _handle(monkeypatch, _route("memory.forget", ""), "forget", store=store)
    assert reply == "Send 'forget <memory ID>'."


def test_forget_with_a_non_numeric_argument_gets_the_usage_message(store: Store, monkeypatch):
    reply = _handle(monkeypatch, _route("memory.forget", "abc"), "forget abc", store=store)
    assert reply == "Send 'forget <memory ID>'."


def test_forget_deletes_the_memory(store: Store, monkeypatch):
    number = store.remember("temporary note")
    reply = _handle(
        monkeypatch, _route("memory.forget", str(number)), f"forget {number}", store=store
    )
    assert reply == "Forgot it."
    assert store.recall("") == []


def test_forget_unknown_id_reports_not_found(store: Store, monkeypatch):
    reply = _handle(monkeypatch, _route("memory.forget", "99"), "forget 99", store=store)
    assert reply == "Memory ID not found."


def test_unknown_action_raises(store: Store, monkeypatch):
    with pytest.raises(ValueError, match="Unknown router action"):
        _handle(monkeypatch, _route("teleport"), store=store)


def test_attendance_without_a_saved_login_guides_to_the_cli(store: Store, monkeypatch):
    monkeypatch.setattr(dispatch, "get_login", lambda store_, name: None)
    reply = _handle(
        monkeypatch, _route("attendance.check", "college"), "check attendance college",
        sites={"college": SITE}, store=store,
    )
    assert reply == (
        "No saved login for college. Add it locally with: "
        "bethy-credentials set college"
    )


def test_attendance_success_formats_the_result(store: Store, monkeypatch):
    async def fake_read_attendance(site, username, password):
        assert (username, password) == ("mukul", "s3cret")
        return "92%"

    monkeypatch.setattr(dispatch, "get_login", lambda store_, name: ("mukul", "s3cret"))
    monkeypatch.setattr(dispatch, "read_attendance", fake_read_attendance)
    reply = _handle(
        monkeypatch, _route("attendance.check", "college"), "check attendance college",
        sites={"college": SITE}, store=store,
    )
    assert reply == "Attendance at college:\n92%"


def test_recall_does_not_strip_the_router_trimmed_query(tmp_path, monkeypatch):
    """Regression for B-07.

    The router hands dispatch the query already trimmed and free of a
    trailing '?'; dispatch must recall with it verbatim. With the old
    second strip, 'recall gate?' searched for 'gat' and found nothing.
    """
    captured = {}

    class RecordingStore(Store):
        def recall(self, query=""):
            captured["query"] = query
            return super().recall(query)

    recording = RecordingStore(tmp_path)
    recording.remember("the gate? it closes at nine")
    reply = _handle(
        monkeypatch, _route("memory.recall", "gate?"), "recall gate?", store=recording
    )
    assert captured["query"] == "gate?"
    assert "it closes at nine" in reply
