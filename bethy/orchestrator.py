"""Persistent Rust command router and policy gate."""

import asyncio
import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BINARY = ROOT / "orchestrator" / "target" / "release" / "orchestrator"
RESPONSE_TIMEOUT_SECONDS = 5


class Router:
    def __init__(self) -> None:
        self.process: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self._next_id = 1

    async def _spawn(self) -> None:
        binary = Path(os.getenv("BETHY_ORCHESTRATOR_BIN", str(DEFAULT_BINARY)))
        if not binary.is_file():
            raise RuntimeError("Rust orchestrator missing; run python scripts/setup.py")
        self.process = await asyncio.create_subprocess_exec(
            str(binary), str(ROOT / "policy.yaml"),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )

    async def _terminate(self) -> None:
        """Kill the current router process, if any, and forget it.

        Called before re-raising any protocol error so a late or corrupt
        response can never be read as the next request's plan (B-01).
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
        tools, via bethy.agent.handle_action): the request carries the
        tool label instead of chat text, and the router answers with
        the decision alone — no synthetic message is routed or
        re-parsed (B-14).
        """
        plan = await self._exchange({"tool": tool})
        return plan["decision"]

    async def plan(self, text: str, sites: list[str]) -> dict[str, str]:
        return await self._exchange({"text": text, "sites": sites})

    async def _exchange(self, fields: dict) -> dict[str, str]:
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
                raise RuntimeError("Rust orchestrator exited unexpectedly")
            try:
                plan = json.loads(line)
            except (ValueError, UnicodeDecodeError) as error:
                await self._terminate()
                raise RuntimeError("Rust orchestrator sent an invalid response") from error
            if not isinstance(plan, dict) or plan.get("id") != request_id:
                await self._terminate()
                raise RuntimeError(
                    "Rust orchestrator response does not match the request; "
                    "the router was restarted"
                )
            plan.pop("id", None)
            return plan


router = Router()
