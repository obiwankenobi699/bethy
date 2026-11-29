"""Tests for the PolicyClient JSON-lines protocol (bethy/policy_client.py).

A fake subprocess stands in for the Rust router: it reads the request the
Router wrote, and replies through a responder callable. This exercises the
protocol handling (framing, request ids, error recovery) without needing
the compiled Rust binary.
"""

import asyncio
import json

import pytest

from bethy.policy_client import PolicyClient, Router


class _FakeStdin:
    def __init__(self, state):
        self._state = state

    def write(self, data: bytes) -> None:
        self._state["requests"].append(json.loads(data.decode()))

    async def drain(self) -> None:
        return None


class _FakeStdout:
    def __init__(self, state, responder, delay=0.0, raw=None):
        self._state = state
        self._responder = responder
        self._delay = delay
        self._raw = raw

    async def readline(self) -> bytes:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._raw is not None:
            return self._raw
        request = self._state["requests"][-1]
        plan = self._responder(request)
        return (json.dumps(plan) + "\n").encode()


class FakeProcess:
    """Duck-typed stand-in for asyncio.subprocess.Process."""

    def __init__(self, responder, delay=0.0, raw=None):
        state = {"requests": []}
        self.stdin = _FakeStdin(state)
        self.stdout = _FakeStdout(state, responder, delay=delay, raw=raw)
        self.requests = state["requests"]
        self.returncode = None
        self.terminated = False

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def kill(self) -> None:
        self.terminated = True
        self.returncode = -9

    async def wait(self) -> int:
        return self.returncode if self.returncode is not None else 0


def _echo_plan(request):
    plan = {"action": "reply", "argument": "ok", "decision": "ALLOW"}
    if "id" in request:
        plan["id"] = request["id"]
    return plan


def _router_with(process) -> Router:
    router = PolicyClient()
    router.process = process
    return router


def test_plan_round_trip_returns_action_argument_decision():
    process = FakeProcess(_echo_plan)
    router = _router_with(process)
    plan = asyncio.run(router.plan("help", []))
    assert plan == {"action": "reply", "argument": "ok", "decision": "ALLOW"}
    assert process.requests[0]["text"] == "help"
    assert process.requests[0]["sites"] == []


def test_plan_sends_a_request_id():
    process = FakeProcess(_echo_plan)
    router = _router_with(process)
    async def twice():
        await router.plan("help", [])
        await router.plan("help", [])

    asyncio.run(twice())
    ids = [request["id"] for request in process.requests]
    assert ids == sorted(ids)
    assert len(set(ids)) == 2


def test_mismatched_response_id_is_rejected_and_process_restarted():
    def wrong_id(request):
        return {"id": request["id"] + 999, "action": "reply",
                "argument": "stale", "decision": "ALLOW"}

    process = FakeProcess(wrong_id)
    router = _router_with(process)
    with pytest.raises(RuntimeError):
        asyncio.run(router.plan("help", []))
    assert process.terminated is True
    assert router.process is None


def test_eof_is_rejected_and_process_restarted():
    process = FakeProcess(_echo_plan, raw=b"")
    router = _router_with(process)
    with pytest.raises(RuntimeError):
        asyncio.run(router.plan("help", []))
    assert router.process is None


def test_invalid_json_is_rejected_and_process_restarted():
    process = FakeProcess(_echo_plan, raw=b"not json\n")
    router = _router_with(process)
    with pytest.raises(RuntimeError):
        asyncio.run(router.plan("help", []))
    assert process.terminated is True
    assert router.process is None


def test_decision_for_sends_the_tool_label_not_chat_text():
    # Structured callers (MCP, via dispatch.handle_action) ask for a
    # tool's policy decision directly; no chat text is routed (B-14).
    def responder(request):
        assert request["tool"] == "attendance.read"
        assert "text" not in request
        return {"id": request["id"], "action": "", "argument": "",
                "decision": "ALLOW"}

    process = FakeProcess(responder)
    router = _router_with(process)
    assert asyncio.run(router.decision_for("attendance.read")) == "ALLOW"
    assert process.requests[0]["tool"] == "attendance.read"


def test_timeout_restarts_process_so_next_plan_is_not_desynced(monkeypatch):
    import bethy.policy_client as policy_client_module

    monkeypatch.setattr(policy_client_module, "RESPONSE_TIMEOUT_SECONDS", 0.05)
    slow = FakeProcess(_echo_plan, delay=1.0)
    router = _router_with(slow)
    with pytest.raises((asyncio.TimeoutError, TimeoutError)):
        asyncio.run(router.plan("help", []))
    assert slow.terminated is True
    assert router.process is None

    # The next call must use a fresh process and get *its own* response.
    fresh = FakeProcess(_echo_plan)
    router.process = fresh
    plan = asyncio.run(router.route("recall", []))
    assert plan["argument"] == "ok"
    assert fresh.requests[0]["text"] == "recall"
