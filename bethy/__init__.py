"""BETHY — Bot for Everyday Tasks, Helping You.

An owner-only WhatsApp assistant for attendance lookup and explicit
local memory: it receives commands through one WhatsApp transport
(Meta Cloud API or a local Go bridge), routes them through a Rust
policy router, and executes a small set of trusted actions — checking
a configured site's attendance page with locally stored, encrypted
credentials, and remembering/recalling/forgetting explicit notes in
local SQLite.

README.md is the user manual; docs/ARCHITECTURE.md is the single
source of truth for how the system fits together.
"""
