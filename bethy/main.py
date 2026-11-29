"""Backwards-compatible import path for the Cloud API transport.

The implementation moved to bethy.transports.cloud_api (the Meta
webhook app and the Meta API sender are one transport). ``python -m
bethy.main`` and imports of app/run/process from bethy.main keep
working; new code should use bethy.transports.cloud_api.
"""

from bethy.transports.cloud_api import (
    app,
    current_settings,
    main,
    process,
    receive_webhook,
    run,
    startup,
    verify_webhook,
)

__all__ = [
    "app",
    "current_settings",
    "main",
    "process",
    "receive_webhook",
    "run",
    "startup",
    "verify_webhook",
]

if __name__ == "__main__":
    main()
