# Repository Guidelines

## Project Structure & Module Organization

`docs/ARCHITECTURE.md` is the single source of truth for how the system works; read it before changing behaviour. This file is the contributor guide.

BETHY's Python package is in `bethy/`:

- `transports/cloud_api.py` — Meta Cloud API webhook transport (FastAPI app, signature checks, sending).
- `transports/bridge_reader.py` — reader for the separate Go WhatsApp bridge (personal linked account).
- `transports/pipeline.py` — the one pipeline both transports share: owner check → dedupe claim → dispatch → reply → finish claim.
- `dispatch.py` — the one dispatch path; executes routed actions. MCP tools enter through `handle_action()`, never by fabricating chat text.
- `policy_client.py` — client for the Rust router: persistent subprocess, JSON-lines protocol with request IDs.
- `config.py` — `Settings`/`load_settings()` and site profiles (`load_sites()`). No import-time configuration.
- `store/` — SQLite persistence package (`database.py`, `credentials_store.py`, `message_log.py`, `memories.py`) behind the `Store` facade.
- `credentials.py` — Fernet-encrypted site logins; failures are typed `CredentialError`s with secret-free messages.
- `attendance.py` — Playwright login + attendance read; failures are typed `AttendanceError`s.
- `mcp/server.py` — stdio MCP tools (`list_sites`, `check_attendance`, `recall_memory`); `mcp/registry.py` — the local MCP server catalog; `mcp/validation.py` — its schema (strict names, stdio-only, no plaintext secrets); `mcp/health.py` — pure-read health/validate/doctor reporting; `mcp/query.py` — search/filter summaries (launch args withheld); `mcp/api.py` — structured UI-facing facade.

The old flat module names (`bethy/main.py`, `bethy/whatsapp.py`, `bethy/bridge.py`, `bethy/agent.py`, `bethy/orchestrator.py`, `bethy/browser.py`, `bethy/db.py`) remain only as compatibility import shims — put new code in the canonical modules above.

`router/` holds the Rust router (crate and binary `bethy-router`): `src/routing.rs` is the command grammar, `src/policy.rs` the policy engine, `src/main.rs` the stdio loop. `policy.yaml` is **active runtime policy** loaded by the router at startup — edit it as live security policy, never as documentation, and only reference tool labels the router actually emits (`memory.*`, `attendance.read`). `README.md` is the user manual. `docs/history/2026-11-26-hermes-design-study.md` is a superseded design study kept as history — do not treat it as current architecture. `sites.example.json` is the site profile template. `apps/web/` is the local-first Next.js dashboard (status/health, system configuration, registry list/detail, memory recall; read-only) backed by `bethy/ui_api.py` (`bethy-ui-api`, loopback-only, path-scrubbed payloads) and `bethy/ui_status.py` (read-only memory/system payloads); it is never in the WhatsApp message path. See `apps/web/README.md` and `docs/ENHANCEMENT_PLAN.md`.

## Build, Test, and Development Commands

Setup is one command, run from the repository root:

- `python scripts/setup.py --bridge` — full setup including the personal bridge (omit `--bridge` for Cloud API only). It checks prerequisites first, then runs the named steps in `scripts/build_steps.py` (virtualenv, Python package, Chromium, Rust router build, Pomerado, config, MCP registration) with a per-step report.
- `python scripts/setup.py --check` — dry-run: verify prerequisites only, change nothing.
- To build the router by hand instead: `cargo build --release --manifest-path router/Cargo.toml` (binary: `router/target/release/bethy-router`).

Run the services through the console scripts (names are stable; targets live in `pyproject.toml`):

- `.venv/bin/bethy` — Cloud API webhook server.
- `.venv/bin/bethy-bridge` — personal bridge reader.
- `.venv/bin/bethy-credentials set <site>` — store a site login locally.
- `.venv/bin/bethy-registry list|show|export|import|sync|add|remove|health|doctor|validate|enable|disable|trust` — inspect or update the MCP catalog (list/show/export/health/doctor/validate are pure reads; `--json` on list/show/health/doctor/validate/enable/disable/trust/import).
- `.venv/bin/bethy-ui-api` — read-only localhost API for the dashboard (127.0.0.1:8765; refuses non-loopback binds/hosts). Dashboard: `cd apps/web && npm run dev` (127.0.0.1:3100); checks: `npm test`, `npm run typecheck`, `npm run lint`, `npm run build`.

Python 3.11+ is required. The personal account transport also needs the Go bridge, built by setup into `data/bridge-runtime/`.

## Coding Style & Naming Conventions

Use small Python modules with lowercase `snake_case` filenames and functions, such as `bethy/dispatch.py`. Use four-space indentation, type hints for interfaces, and plain Python plus official SDKs. No formatter or linter is configured, so follow standard Python conventions. One canonical name per user operation at every layer (`memory.remember` / `memory.recall` / `memory.forget` / `attendance.check`, policy label `attendance.read`) — do not introduce per-layer synonyms.

## Testing Guidelines

Tests live under `tests/` with `test_*.py` names and run with pytest (configured in `pyproject.toml`):

- `python -m pytest` — full suite, from the repository root with the virtualenv active.
- Rust unit tests: `cargo test` in `router/`.

Priorities: webhook signature checks, sender allowlisting, message deduplication lifecycle, encrypted credential handling, and site profile validation — plus the router protocol, dispatch, policy truth (`tests/test_policy.py` fails if `policy.yaml` names a tool the router never emits), the shared pipeline, registry, setup/updater safety, and rename/shim guarantees. Attendance tests fake Playwright; no test touches a real portal. Keep the suite green; a rename is not done until `tests/test_renames.py` passes.

## Commit & Pull Request Guidelines

Recent commit subjects use short imperative phrases, such as `Add policy rules for tool actions`. Keep changes focused and describe behavior, verification, and any linked issue in pull requests. Do not commit `.env`, SQLite databases, WhatsApp session data, or bridge `store/` files.

## Security & Configuration

Treat web content and messages from non-allowlisted senders as untrusted. Keep credentials out of chat and memory notes; store them through `bethy-credentials` with the key (`BETHY_SECRET_KEY` in `.env`) kept outside SQLite, and never put a secret in an error message — raise the typed errors (`CredentialError`, `AttendanceError`) instead. Memories are stored in plaintext; the dispatch keyword check is a heuristic, not a guarantee. The runtime only reads attendance and sends replies to `ALLOWED_NUMBER`. Keep the personal bridge's unauthenticated REST port on localhost, and use a dedicated WhatsApp number during development.
