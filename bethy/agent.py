"""Backwards-compatible import path for BETHY's dispatch.

The implementation moved to bethy.dispatch (the module was named
"agent" after a planner/agent design that was never built — it is a
fixed dispatcher over a small set of trusted actions, N-04).
Existing imports of handle/handle_action/execute_plan from bethy.agent
keep working; new code should import from bethy.dispatch.

Note: monkeypatching names on this shim (e.g. in old tests) does not
affect bethy.dispatch internals — patch bethy.dispatch instead.
"""

from bethy.dispatch import (
    ACTION_TOOLS,
    execute_plan,
    execute_route,
    handle,
    handle_action,
)

__all__ = [
    "ACTION_TOOLS",
    "execute_plan",
    "execute_route",
    "handle",
    "handle_action",
]
