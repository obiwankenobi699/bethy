"""Tests for the shared transport pipeline and structured dispatch.

Piece 10 (B-14, B-18, B-33; S-02/S-03/S-04): both WhatsApp transports
run the one pipeline in bethy/transports/pipeline.py — owner check,
dedupe claim/finish, dispatch, reply — and the MCP tools call the
dispatch core with a structured action (bethy.dispatch.handle_action)
instead of fabricating chat text for the router to re-parse.
"""

import asyncio
from pathlib import Path

import httpx
import pytest

from bethy import dispatch
from bethy.store import Store
from bethy.transports import pipeline
from bethy.transports.pipeline import handle_incoming, send_with_retry

ALLOWED = "919876543210"


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def sent():
    messages = []

    async def send(text: str) -> None:
        messages.append(text)

    send.messages = messages
    return send


@pytest.fixture(autouse=True)
def fake_dispatch(monkeypatch):
    async def fake_handle(text, sites, store):
        return f"reply to {text}"

    monkeypatch.setattr(pipeline, "handle", fake_handle)
    return fake_handle


def _incoming(store, sent, **overrides):
    kwargs = dict(
        store=store,
        sites={},
        message_id="m1",
        sender_number=ALLOWED,
        text="help",
        allowed_number=ALLOWED,
        send=sent,
    )
    kwargs.update(overrides)
    return _run(handle_incoming(**kwargs))


def test_owner_message_is_dispatched_and_replied(store: Store, sent):
    assert _incoming(store, sent) == "done"
    assert sent.messages == ["reply to help"]


def test_non_owner_is_skipped_without_a_claim(store: Store, sent):
    assert _incoming(store, sent, sender_number="100000000000") == "skipped"
    assert sent.messages == []
    # No claim was taken: the same id from the owner still processes.
    assert _incoming(store, sent) == "done"


def test_empty_text_or_id_is_skipped(store: Store, sent):
    assert _incoming(store, sent, text="") == "skipped"
    assert _incoming(store, sent, message_id="") == "skipped"
    assert sent.messages == []


def test_duplicate_delivery_is_not_processed_twice(store: Store, sent):
    assert _incoming(store, sent) == "done"
    assert _incoming(store, sent) == "duplicate"
    assert sent.messages == ["reply to help"]


def test_dispatch_failure_sends_the_shared_error_reply(store: Store, sent, monkeypatch):
    async def broken_handle(text, sites, store):
        raise RuntimeError("boom")

    monkeypatch.setattr(pipeline, "handle", broken_handle)
    assert _incoming(store, sent) == "failed"
    assert sent.messages == [pipeline.ERROR_REPLY]
    # A failed claim is reclaimable: the redelivery is processed.
    async def working_handle(text, sites, store):
        return f"reply to {text}"

    monkeypatch.setattr(pipeline, "handle", working_handle)
    assert _incoming(store, sent) == "done"


def test_send_failure_marks_the_message_failed(store: Store):
    async def broken_send(text: str) -> None:
        raise RuntimeError("network down")

    assert _incoming(store, broken_send) == "failed"


# -- send_with_retry (B-33) --------------------------------------------


def _status_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "http://localhost/send")
    return httpx.HTTPStatusError(
        "error", request=request, response=httpx.Response(status, request=request)
    )


def test_retry_recovers_from_a_transient_status():
    calls = 0

    async def flaky():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise _status_error(500)
        return httpx.Response(200)

    response = _run(send_with_retry(flaky, backoff_seconds=0))
    assert response.status_code == 200
    assert calls == 2


def test_retry_recovers_from_a_transport_error():
    calls = 0

    async def flaky():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("down", request=httpx.Request("POST", "http://x"))
        return httpx.Response(200)

    assert _run(send_with_retry(flaky, backoff_seconds=0)).status_code == 200
    assert calls == 2


def test_retry_does_not_repeat_a_client_error():
    calls = 0

    async def bad_request():
        nonlocal calls
        calls += 1
        raise _status_error(400)

    with pytest.raises(httpx.HTTPStatusError):
        _run(send_with_retry(bad_request, backoff_seconds=0))
    assert calls == 1


def test_retry_gives_up_after_the_second_attempt():
    calls = 0

    async def always_down():
        nonlocal calls
        calls += 1
        raise _status_error(503)

    with pytest.raises(httpx.HTTPStatusError):
        _run(send_with_retry(always_down, backoff_seconds=0))
    assert calls == 2


# -- structured dispatch for MCP (B-14) ---------------------------------


class _FakePolicyClient:
    """Router stand-in: decisions by tool label, no text routing."""

    def __init__(self, decisions=None):
        self.decisions = decisions or {}
        self.asked = []

    async def decision_for(self, tool: str) -> str:
        self.asked.append(tool)
        return self.decisions.get(tool, "ALLOW")

    async def route(self, text, sites):  # pragma: no cover - must not be used
        raise AssertionError("structured dispatch must not route chat text")


def test_handle_action_remember_is_policy_gated_by_tool(monkeypatch, store: Store):
    fake = _FakePolicyClient()
    monkeypatch.setattr(dispatch, "policy_client", fake)
    reply = _run(dispatch.handle_action("memory.remember", "the gate closes at nine", {}, store))
    assert reply == "Remembered as #1."
    assert fake.asked == ["memory.remember"]
    assert [note for _, note in store.recall("gate")] == ["the gate closes at nine"]


def test_handle_action_respects_an_ask_decision(monkeypatch, store: Store):
    fake = _FakePolicyClient({"memory.forget": "ASK"})
    monkeypatch.setattr(dispatch, "policy_client", fake)
    number = store.remember("temporary")
    reply = _run(dispatch.handle_action("memory.forget", str(number), {}, store))
    assert reply == "This action requires approval, which is not configured yet."
    assert store.recall("temporary") != []


def test_handle_action_attendance_matches_the_chat_path(monkeypatch, store: Store):
    from bethy.config import Site

    site = Site(
        name="college",
        login_url="https://portal.example.edu/login",
        username_selector="#username",
        password_selector="#password",
        submit_selector="#submit",
        attendance_url="https://portal.example.edu/attendance",
        attendance_selector=".attendance",
    )

    async def fake_read_attendance(site_, username, password):
        assert (username, password) == ("mukul", "s3cret")
        return "92%"

    monkeypatch.setattr(dispatch, "policy_client", _FakePolicyClient())
    monkeypatch.setattr(dispatch, "get_login", lambda store_, name: ("mukul", "s3cret"))
    monkeypatch.setattr(dispatch, "read_attendance", fake_read_attendance)
    reply = _run(
        dispatch.handle_action("attendance.check", "college", {"college": site}, store)
    )
    assert reply == "Attendance at college:\n92%"


def test_mcp_server_uses_structured_dispatch_not_fabricated_text():
    source = (
        Path(__file__).resolve().parents[1] / "bethy" / "mcp" / "server.py"
    ).read_text()
    assert "handle_action" in source
    assert 'f"check attendance' not in source
    assert '"recall " +' not in source
    assert "policy_client.route" not in source
