# Repository Guidelines

## Project Structure & Module Organization

BETHY's Python package is in `bethy/`. `transports/cloud_api.py` serves Meta webhooks, `transports/bridge_reader.py` connects to the separate Go WhatsApp bridge, `attendance.py` reads configured sites, `dispatch.py` executes routed commands, `policy_client.py` talks to the Rust router in `router/`, and `credentials.py` manages encrypted logins. `README.md` documents setup; `sites.example.json` is the site profile template. `REPORT_AND_HERMES_VERDICT.md` contains earlier design notes. `policy.yaml` is different: it contains active runtime rules, loaded by the Rust router at startup — edit it as live security policy, not documentation.

## Build, Test, and Development Commands

Install and run the current package with:

- `cp .env.example .env` — create local configuration; fill in the owner number and the selected WhatsApp transport.
- `pip install -e .` — install the package in editable mode.
- `python -m playwright install chromium` — install the headless browser.
- `python -m bethy.main` — run the Cloud API webhook, or `bethy-bridge` for the personal account bridge.

Python 3.11+ is required. The personal account transport also needs the separate Go bridge.

## Coding Style & Naming Conventions

Use small Python modules with lowercase `snake_case` filenames and functions, such as `bethy/whatsapp.py`. Use four-space indentation, type hints for interfaces, and plain Python plus official SDKs. No formatter or linter is configured yet, so follow standard Python conventions.

## Testing Guidelines

Place future tests under `tests/` with `test_*.py` names. Prioritize webhook signature checks, sender allowlisting, message deduplication, encrypted credential handling, and site profile validation. No test framework, test command, or coverage threshold is configured yet.

## Commit & Pull Request Guidelines

Recent commit subjects use short imperative phrases, such as `Add policy rules for tool actions`. Keep changes focused and describe behavior, verification, and any linked issue in pull requests. Include a screenshot or demo for dashboard changes. Do not commit `.env`, SQLite databases, WhatsApp session data, or bridge `store/` files.

## Security & Configuration

Treat web content and messages from non-allowlisted senders as untrusted. Keep credentials out of chat and memory notes; store them through `bethy-credentials` with a key kept outside SQLite. The runtime only reads attendance and sends replies to `ALLOWED_NUMBER`. Keep the personal bridge's unauthenticated REST port private, and use a dedicated WhatsApp number during development.
