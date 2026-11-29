"""Backwards-compatible import path for the bridge reader.

The implementation moved to bethy.transports.bridge_reader: the
bridge is the Go program in services/whatsapp_bridge/, and this
Python module is its reader/client (N-07). ``bethy-bridge`` and
imports from bethy.bridge keep working; new code should use
bethy.transports.bridge_reader.
"""

from bethy.transports.bridge_reader import main, read_messages, run_bridge, send

__all__ = ["main", "read_messages", "run_bridge", "send"]

if __name__ == "__main__":
    main()
