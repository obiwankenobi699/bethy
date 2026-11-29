"""Backwards-compatible import path for BETHY's storage.

The implementation moved to the bethy.store package (split by domain:
credentials, message log, memories — see bethy/store/__init__.py).
Existing imports of ``Store`` and ``MESSAGE_CLAIM_STALE_SECONDS`` from
bethy.db keep working; new code should import from bethy.store.
"""

from bethy.store import MESSAGE_CLAIM_STALE_SECONDS, Store

__all__ = ["MESSAGE_CLAIM_STALE_SECONDS", "Store"]
