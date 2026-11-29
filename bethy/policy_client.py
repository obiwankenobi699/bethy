"""Python client for the persistent Rust router and policy gate.

The Rust program (crate ``bethy-router`` in ``router/``) does the
actual routing and policy work; this module is only its client: it
spawns the router as a persistent subprocess and speaks JSON-lines
to it. It used to be called ``bethy.orchestrator`` after the process
it talks to, which made a string-matching router sound like an
orchestrator (N-01) and a single routed command sound like a
multi-step ``Plan`` (N-05) — the reply type is a ``Route``.
"""

import asyncio
import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BINARY = ROOT / "router" / "target" / "release" / "bethy-router"
RESPONSE_TIMEOUT_SECONDS = 5

#: A Route is the router's reply: {"action", "argument", "decision"}.
Route = dict[str, str]


class PolicyClient:
    def __init__(self) -> None:
        self.process: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self._next_id = 1

    async def _spawn(self) -> None:
        binary = Path(os.getenv("BETHY_ORCHESTRATOR_BIN", str(DEFAULT_BINARY)))
        if not binary.is_file():
            raise RuntimeError("Rust router missing; run python scripts/setup.py")
        self.process = await asyncio.create_subprocess_exec(
            str(binary), str(ROOT / "policy.yaml"),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )

    async def _terminate(self) -> None:
        """Kill the current router process, if any, and forget it.

        Called before re-raising any protocol error so a late or corrupt
        response can never be read as the next request's route (B-01).
        """
        process, self.process = self.process, None
        if process is None or process.returncode is not None:
            return
        try:
            process.terminate()
        except ProcessLookupError:
            return
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()

    async def close(self) -> None:
        async with self.lock:
            await self._terminate()

    async def decision_for(self, tool: str) -> str:
        """Return the policy decision (ALLOW/ASK/DENY) for a tool label.

        For structured callers that already know the action (the MCP
        tools, via bethy.dispatch.handle_action): the request carries
        the tool label instead of chat text, and the router answers
        with the decision alone — no synthetic message is routed or
        re-parsed (B-14).
        """
        route = await self._exchange({"tool": tool})
        return route["decision"]

    async def route(self, text: str, sites: list[str]) -> Route:
        """Route one chat message to a single action + policy decision."""
        return await self._exchange({"text": text, "sites": sites})

    # Backwards-compatible alias: this method was called plan() when
    # the reply type was called Plan.
    plan = route

    async def _exchange(self, fields: dict) -> Route:
        async with self.lock:
            if self.process is None or self.process.returncode is not None:
                await self._spawn()
            assert self.process is not None
            assert self.process.stdin is not None and self.process.stdout is not None
            request_id = self._next_id
            self._next_id += 1
            request = {"id": request_id, **fields}
            try:
                self.process.stdin.write((json.dumps(request) + "\n").encode())
                await self.process.stdin.drain()
                line = await asyncio.wait_for(
                    self.process.stdout.readline(),
                    timeout=RESPONSE_TIMEOUT_SECONDS,
                )
            except Exception:
                await self._terminate()
                raise
            if not line:
                await self._terminate()
                raise RuntimeError("Rust router exited unexpectedly")
            try:
                route = json.loads(line)
            except (ValueError, UnicodeDecodeError) as error:
                await self._terminate()
                raise RuntimeError("Rust router sent an invalid response") from error
            if not isinstance(route, dict) or route.get("id") != request_id:
                await self._terminate()
                raise RuntimeError(
                    "Rust router response does not match the request; "
                    "the router was restarted"
                )
            route.pop("id", None)
            return route


#: Backwards-compatible alias: the client class was called Router.
Router = PolicyClient

policy_client = PolicyClient()

#: Backwards-compatible alias for the shared client instance.
router = policy_client
