# BETHY

BETHY is a small personal assistant that receives WhatsApp messages through either Meta's official Cloud API or the local REST endpoint in [the owner's WhatsApp bridge fork](https://github.com/obiwankenobi699/whatsapp-mcp). It reads attendance from a configured college website in a headless browser and accepts requests only from `ALLOWED_NUMBER`. The older design study is in `REPORT_AND_HERMES_VERDICT.md`.

## What works in this version

- Verifies Meta webhook subscriptions and checks the signature of incoming webhook requests.
- Deduplicates message IDs and ignores messages from numbers other than the owner.
- Accepts `check attendance`, `check attendance college`, and `help` over WhatsApp.
- Keeps explicit local memories with `remember <fact>`, `recall [topic]`, and `forget <memory ID>`. These are searchable notes in SQLite, inspired by [Supermemory's Instinct teardown](https://supermemory.ai/blog/reverse-engineering-instinct-memory/) and [Hermes's bounded memory and session search](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/features/memory.md). Memories are not sent to Supermemory or any other service.
- Logs into a site configured in `sites.json` using Playwright Chromium and returns text from its attendance element.
- Stores named site usernames and passwords encrypted in a local SQLite database. The encryption key lives in `.env`, outside the database. Credentials are entered through a local terminal, never over WhatsApp. Only sites with a `sites.json` profile can be used for attendance lookup.

This version supports read-only attendance lookup, explicit fact memory, and a local MCP server/catalog. It does not yet handle CAPTCHA, one-time passwords, single sign-on, arbitrary website tasks, or an LLM planner. A real college profile needs the portal URL and its form selectors.

## Setup

Requires Python 3.11+ and either a Meta WhatsApp Cloud API number or the Go bridge from the owner's fork. The Cloud API also needs a public HTTPS URL for Meta's webhook. The server binds to localhost; put a trusted HTTPS reverse proxy or tunnel in front of it. Run this from the repository root:

```sh
python scripts/setup.py --bridge
```

Setup creates `.venv`, installs Chromium and Python dependencies, clones and builds the owner's fork under ignored `data/`, creates `.env` with an encryption key, and registers the BETHY and Pomerado MCP servers locally. It does not overwrite existing credentials or site profiles. Omit `--bridge` for Cloud API only. Fill in `ALLOWED_NUMBER` with your own phone number in international format without `+`. Update `sites.json` with the real HTTPS login and attendance URLs and CSS selectors. Profile names must be simple identifiers such as `college`. The example URLs are placeholders.

Save a site login locally:

```sh
.venv/bin/bethy-credentials set college
```

For the **official Cloud API**, fill in the `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, and `WHATSAPP_API_VERSION` fields, then run `python -m bethy.main`. In Meta's configuration, subscribe the app to message webhooks at `https://YOUR_HOST/webhook` using the same verify token.

For a **personal linked account**, run `data/whatsapp-mcp/whatsapp-bridge/bethy-whatsapp-bridge` from its `whatsapp-bridge` directory and scan its QR code, then run `.venv/bin/bethy-bridge` from the repository root. Setup sets `WHATSAPP_BRIDGE_DB` automatically and patches the local fork to bind its unauthenticated REST port to localhost. BETHY reads only new messages after it starts and calls `/api/send` directly. Use a dedicated WhatsApp number. Do not run both transports against the same number at once.

## Website MCP integrations

The local registry is `data/mcp_registry.json`. Run `.venv/bin/bethy-registry list` to see servers or `export` to produce standard `mcpServers` JSON. Listing or exporting automatically discovers Pomerado launchers under `integrations/`; `.venv/bin/bethy-registry sync` also refreshes the catalog directly. BETHY exposes `list_sites`, `check_attendance`, and `recall_memory` through its own stdio server. Pomerado's mint server is registered when Node is present. It needs `OPENAI_API_KEY` in its process environment to **create** a site integration; creation uses paid model calls. The current WhatsApp agent does not yet plan or call arbitrary catalog tools.

[Pomerado](https://github.com/Pomerado/pomerado/blob/main/docs/getting-started.md) generates local site MCP tools. [Parse.bot](https://www.ycombinator.com/companies/parse-bot) instead hosts APIs derived from website network calls; its reported speedup is a vendor claim, not a BETHY measurement. Parse needs an account and API key and is not connected here.

To use more than one site, add profiles to `sites.json` and include the profile name in the request.

## Security and data

The local `data/bethy.sqlite3` file contains encrypted site credentials, plaintext memory notes, and processed message IDs. Back up the encryption key separately; losing it makes saved credentials unreadable. Do not commit `.env`, `sites.json`, `data/`, WhatsApp tokens, or site passwords. The browser uses a fresh, temporary context for each lookup and does not save session cookies. Site text is returned as data; it is never treated as instructions. Do not send passwords in WhatsApp messages or save them as memory notes.

## Development

Source lives in `bethy/`: `main.py` handles Cloud API webhooks, `bridge.py` connects to the personal account bridge, `credentials.py` manages encrypted logins, `browser.py` reads sites, and `registry.py` manages local MCP launchers. No formatter, linter, or automated test suite is configured yet. `policy.yaml` is a design artifact from the earlier plan and is not loaded by this read-only implementation.
