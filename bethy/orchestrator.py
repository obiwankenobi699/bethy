"""Backwards-compatible import path for the Rust router's client.

The implementation moved to bethy.policy_client: this module is the
*client* of the Rust bethy-router process, not an orchestrator
(N-01), and its reply type was renamed Plan -> Route (N-05).
Existing imports of Router, router, plan() and the module constants
from bethy.orchestrator keep working; new code should import from
bethy.policy_client.
"""

from bethy.policy_client import (
    DEFAULT_BINARY,
    RESPONSE_TIMEOUT_SECONDS,
    ROOT,
    PolicyClient,
    Route,
    Router,
    policy_client,
    router,
)

__all__ = [
    "DEFAULT_BINARY",
    "RESPONSE_TIMEOUT_SECONDS",
    "ROOT",
    "PolicyClient",
    "Route",
    "Router",
    "policy_client",
    "router",
]
