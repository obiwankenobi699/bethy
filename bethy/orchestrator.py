"""Persistent Rust command router and policy gate."""

import asyncio
import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BINARY = ROOT / "orchestrator" / "target" / "release" / "orchestrator"


class Router:
    def __init__(self) -> None:
        self.process: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()

    async def plan(self, text: str, sites: list[str]) -> dict[str, str]:
        async with self.lock:
            if self.process is None or self.process.returncode is not None:
                binary = Path(os.getenv("BETHY_ORCHESTRATOR_BIN", str(DEFAULT_BINARY)))
                if not binary.is_file():
                    raise RuntimeError("Rust orchestrator missing; run python scripts/setup.py")
                self.process = await asyncio.create_subprocess_exec(
                    str(binary), str(ROOT / "policy.yaml"),
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
            assert self.process.stdin is not None and self.process.stdout is not None
            self.process.stdin.write((json.dumps({"text": text, "sites": sites}) + "\n").encode())
            await self.process.stdin.drain()
            line = await asyncio.wait_for(self.process.stdout.readline(), timeout=5)
            if not line:
                raise RuntimeError("Rust orchestrator exited unexpectedly")
            return json.loads(line)


router = Router()
