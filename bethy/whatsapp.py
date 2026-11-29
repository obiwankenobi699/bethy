"""Backwards-compatible import path for the Cloud API primitives.

Signature verification, payload parsing and sending moved to
bethy.transports.cloud_api, where the rest of the Meta transport
lives. Existing imports from bethy.whatsapp keep working.
"""

from bethy.transports.cloud_api import incoming_texts, send_text, valid_signature

__all__ = ["incoming_texts", "send_text", "valid_signature"]
