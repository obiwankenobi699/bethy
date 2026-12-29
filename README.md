# BETHY — Bot for Everyday Tasks, Helping You

BETHY is an owner-only WhatsApp assistant for attendance lookup and explicit local memory. It receives messages through either Meta's official Cloud API or a local Go bridge for a personal linked account. A persistent Rust router (`bethy-router`) routes commands and applies `policy.yaml`; Python handles attendance reads, encrypted credentials, memory, and replies. Website MCP generation is available through the included Pomerado source. How the system fits together is documented in `docs/ARCHITECTURE.md`; the earlier design study is preserved as history in `docs/history/2026-11-26-hermes-design-study.md`. The 2026-12-29 enhancement sprint (local-first Next.js UI, MCP registry hardening, and stronger fallbacks) is recorded in `docs/ENHANCEMENT_PLAN.md`, and the staged manual test checklist lives in `docs/TESTING.md`.

## Repository layout

| Path | Purpose |
| --- | --- |
| `bethy/` | Python package: transports, dispatch, store, credentials, attendance, and MCP server/registry |
| `apps/web/` | Local-first Next.js dashboard (status/health, MCP registry, memory recall), loopback-only |
| `router/` | Rust command router and policy gate (crate `bethy-router`) |
| `services/site_mcp/` | Pomerado source for generating website MCP integrations |
| `services/whatsapp_bridge/` | WhatsApp bridge source for a personal linked account |
| `scripts/` | Local setup (`setup.py` + `build_steps.py`) and service source updates (`update_services.py`) |
| `docs/` | `ARCHITECTURE.md` (single source of truth), `TESTING.md` (staged test checklist), `ENHANCEMENT_PLAN.md` (sprint record), and `history/` (superseded design study) |
| `tests/` | Python test suite (pytest) |
| `data/`, `integrations/` | Ignored runtime state and generated site integrations |

Both service source trees are regular repository files, so a published checkout contains the code needed to build them. Their original repositories and pinned revisions are recorded in `services/upstreams.json`; their licenses remain in each source tree. Build output, login sessions, and credentials stay outside Git.

## Requirements

- Linux or macOS, Python 3.11+, and a working Chromium installation through Playwright.
- Rust/Cargo for `router/`, Node 24.21+ with Corepack for `services/site_mcp/`, and Go for the personal WhatsApp bridge. `mise` can install the pinned Rust, Node, and Go versions during setup.
- A dedicated WhatsApp number. Choose **one** transport: Meta Cloud API or the personal linked-account bridge.
- For attendance, the real HTTPS portal URLs and CSS selectors. The supplied `sites.example.json` is only a template.
- An OpenAI API key only if you want Pomerado to **create** a new website integration. BETHY's existing attendance lookup and memory commands do not need that key.

## What works in this version

- Verifies Meta webhook subscriptions and checks the signature of incoming webhook requests.
- Deduplicates message IDs and ignores messages from numbers other than the owner.
- Routes commands and enforces allow/ask/deny decisions in the Rust router. Actions requiring approval are unavailable until an approval flow exists.
- Accepts `check attendance`, `check attendance college`, and `help` over WhatsApp.
- Keeps explicit local memories with `remember <fact>`, `recall [topic]`, and `forget <memory ID>`. These are searchable notes in SQLite, inspired by [Supermemory's Instinct teardown](https://supermemory.ai/blog/reverse-engineering-instinct-memory/) and [Hermes's bounded memory and session search](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/features/memory.md). Memories are not sent to Supermemory or any other service.
- Logs into a site configured in `sites.json` using Playwright Chromium and returns text from its attendance element.
- Stores named site usernames and passwords encrypted in a local SQLite database. The encryption key lives in `.env`, outside the database. Credentials are entered through a local terminal, never over WhatsApp. Only sites with a `sites.json` profile can be used for attendance lookup.

The message path is: WhatsApp transport → owner and duplicate checks → Rust policy decision → Python action → reply to `ALLOWED_NUMBER`. Policy decisions of `ASK` do not execute because an approval flow is not implemented yet.

## Install and configure

From the repository root, run one setup command. Use `--bridge` if you will connect a personal WhatsApp account; omit it for Cloud API only.

```sh
python scripts/setup.py --bridge
# or: python scripts/setup.py
```

Setup first checks prerequisites (Python 3.11+, a Rust toolchain, and Go for `--bridge`) before changing anything; `python scripts/setup.py --check` runs only that verification and mutates nothing. Setup then creates `.venv`, installs the Python package and Chromium, builds the release `bethy-router` binary and Pomerado, and writes `.env` and `sites.json` if absent, printing a per-step report (`[ok] / [skipped] / [warning] / [failed]`). The Pomerado step is optional: if it fails, setup warns and completes with a working core. `--bridge` also builds the Go bridge into `data/bridge-runtime/`. No upstream clone is needed. Existing credentials and site profiles are preserved, and a setup re-run never replaces a non-empty `BETHY_SECRET_KEY` in `.env`.

1. In `.env`, replace `ALLOWED_NUMBER` with your number in international format without `+`, for example `919876543210`. The setup generated `BETHY_SECRET_KEY` encrypts site credentials. Keep it private and back it up separately.
2. In `sites.json`, replace the example college URLs and CSS selectors with the real login and attendance page details. Profile names are simple identifiers such as `college`; both URLs must use HTTPS. Add more profiles for more sites.
3. Save each site's username and password in the local encrypted store. This terminal command prompts for both values without sending them through WhatsApp:


   ```sh
   .venv/bin/bethy-credentials set college
   ```

4. Start **one** of the WhatsApp transports below. Send `help` from `ALLOWED_NUMBER`, then `check attendance college`. The bridge and Cloud API must not use the same number at the same time.

### Meta Cloud API

Fill in `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, and `WHATSAPP_API_VERSION` in `.env`, then start the webhook server:

```sh
.venv/bin/bethy
```

The server listens on `127.0.0.1:8000`. Expose `https://YOUR_HOST/webhook` through a trusted HTTPS reverse proxy or tunnel, and subscribe Meta's message webhook using the same verify token. GET `/webhook` verifies the subscription; POST `/webhook` verifies Meta's request signature before processing messages.

### Personal linked account

Start the Go bridge in its runtime directory. Scan the QR code with the dedicated WhatsApp account, then start BETHY's bridge reader in another terminal:

```sh
cd data/bridge-runtime
./bethy-whatsapp-bridge
```

```sh
.venv/bin/bethy-bridge
```

Run the second command from the repository root. Setup sets `WHATSAPP_BRIDGE_DB` to the bridge's local SQLite store. The bridge source is in `services/whatsapp_bridge/`; BETHY builds a temporary copy that binds its unauthenticated REST endpoint to localhost. The reader processes new messages after startup, accepts direct messages only from `ALLOWED_NUMBER`, and sends replies through `/api/send`. Pairing the phone requires a one-time QR scan; a fresh checkout contains no session credentials.

## Owner commands

| Message | Result |
| --- | --- |
| `help` | Show available commands |
| `check attendance [site]` | Read the configured site's attendance element in headless Chromium |
| `remember <fact>` | Save an explicit note of up to 500 characters |
| `recall [topic]` | Search saved notes |
| `forget <memory ID>` | Delete a saved note |

With one site profile, `check attendance` can omit the site name. Attendance reads use a fresh temporary context and return at most 2,000 characters. Messages that do not match a command receive the help reply; a question that merely mentions attendance (for example "is attendance compulsory tomorrow?") does not trigger a login. Do not send passwords or tokens as memory notes.

## Website MCP integrations

Setup registers BETHY's own stdio MCP server and the source-built Pomerado minter in `data/mcp_registry.json`. BETHY's server offers `list_sites`, `check_attendance`, and `recall_memory`. Inspect or export the catalog with:

```sh
.venv/bin/bethy-registry list [--search TEXT] [--enabled|--disabled] [--trust LEVEL] [--tool NAME] [--details]
.venv/bin/bethy-registry show NAME [--full]   # one server; launch args only with --full
.venv/bin/bethy-registry export [--output FILE [--force]]
.venv/bin/bethy-registry import FILE|- [--on-conflict fail|skip|replace] [--trust local|untrusted]
.venv/bin/bethy-registry health        # per-server status, launches nothing
.venv/bin/bethy-registry doctor        # health plus actionable fix hints
.venv/bin/bethy-registry validate      # schema-check the live catalog file
.venv/bin/bethy-registry enable|disable NAME  # reversible; entry stays recorded
.venv/bin/bethy-registry trust NAME local|untrusted
```

`export` prints standard `mcpServers` JSON for a compatible client (or writes it atomically, mode `0600`, with `--output`; existing files need `--force`). `import` reads such a document back: it is validated as a whole and applied all-or-nothing, name conflicts fail unless `--on-conflict` says otherwise, the built-in entry cannot be imported, and new entries always start **disabled** with the `--trust` level (default `untrusted`) — trust/enablement claims inside the file are ignored, so review, then `enable`/`trust` each server yourself. The catalog is schema-validated on every read and write (strict names, `stdio` transport only, no plaintext secrets — declare variable names in `requires_env` instead), entries carry `enabled`/`trust` metadata, and `list`/`show`/`health`/`doctor`/`validate`/`enable`/`disable`/`trust` accept `--json` (errors carry a stable `code`) for scripts and the local UI. Summaries withhold launch arguments; the built-in server's `builtin` trust is fixed and no other entry may claim it. Pomerado starts from `services/site_mcp/dist/` and offers tools to mint website integrations. Give its process `OPENAI_API_KEY` through the MCP client's environment; minting makes paid model calls. Follow [Pomerado's getting-started guide](https://github.com/Pomerado/pomerado/blob/main/docs/getting-started.md) for the client-specific connection and mint prompts. A completed integration is written under ignored `integrations/`; refresh the catalog with `.venv/bin/bethy-registry sync`. Its generated `mcp.mjs` and `mcp.json` are then registered as a local server.

`bethy/mcp/server.py` serves built-in tools; `bethy/mcp/registry.py` stores launch commands. To register another local stdio server, run `.venv/bin/bethy-registry add NAME EXECUTABLE [ARGS...]`; `remove NAME` removes it. BETHY's own `check_attendance` and `recall_memory` MCP tools are policy-gated through the Rust router; `list_sites` is a plain local read with no policy check. Clients using an exported catalog must enforce their own permissions. BETHY's WhatsApp dispatch does not plan, mint, or invoke arbitrary catalog tools on its own.

[Pomerado](https://github.com/Pomerado/pomerado/blob/main/docs/getting-started.md) generates local site MCP tools. [Parse.bot](https://www.ycombinator.com/companies/parse-bot) instead hosts APIs derived from website network calls; its reported speedup is a provider claim, not a BETHY measurement. Parse needs an account and API key and is not connected here.

## Local UI

BETHY's interface is WhatsApp; alongside it there is now a **local-first Next.js dashboard** in `apps/web/` for Linux and macOS — not a native desktop app — because the core already runs as local Python/MCP services and a UI only needs a thin localhost API in front of them. It shows registry status/health, MCP registry list/detail views, a system configuration panel (attendance sites, router, bridge, Cloud API, storage — booleans and site names only), and a read-only memory recall page, with explicit loading, empty, degraded, validation, and error states (API down, registry recovered from backup, corrupt catalog, unreadable database). It is read-only by deliberate decision: registry mutations stay on the `bethy-registry` CLI and memory remember/forget stay on WhatsApp, where the validated paths already apply — a browser mutation surface would need its own auth story for no gain on a single-owner local tool (see `docs/ARCHITECTURE.md`).

Run both loopback-only processes, then open <http://127.0.0.1:3100>:

```bash
.venv/bin/bethy-ui-api   # read-only localhost API on 127.0.0.1:8765
cd apps/web && npm install && npm run dev   # dashboard on 127.0.0.1:3100
```

Both bind `127.0.0.1` only and reject non-loopback `Host` headers; the API refuses a non-loopback `BETHY_UI_API_HOST`, and the dashboard refuses a non-loopback `BETHY_API_URL`. No secret values reach the browser: launch arguments are withheld, `requires_env` is names-only, filesystem paths are scrubbed, and memory recall opens the SQLite file read-only without creating it. The WhatsApp message path does not depend on the UI. Details: `apps/web/README.md`; rationale and slices: `docs/ENHANCEMENT_PLAN.md`.

## Fallbacks and recovery

BETHY prefers a specific, actionable failure over a silent one:

- **MCP registry**: the catalog is schema-validated on every read and
  write (strict names, `stdio` only, no plaintext secrets, bounded
  size). Writes are atomic (temp file, fsync, `0600`, rename), never
  follow symlinks, serialize on a file lock, and keep a
  last-known-good `data/mcp_registry.json.bak` — a corrupt current
  file can never overwrite a good backup. A corrupt, invalid,
  oversized, or missing registry recovers from that backup and the
  recovery is logged (and shown in `bethy-registry health` and on the
  dashboard); if both copies are unreadable, `bethy-registry doctor`
  reports exactly how to fix or reset it instead of a traceback.
  Import is all-or-nothing and grants nothing: new entries land
  disabled and untrusted until you promote them.
- **Dashboard/API down**: the Next.js UI and `bethy-ui-api` are
  observers. If the API is stopped, the dashboard renders an explicit
  unavailable state naming the start command; if both are stopped,
  WhatsApp commands are completely unaffected. A corrupt registry,
  missing/unreadable memory database, or unparsable `sites.json`
  renders as a named degraded state, never a crash, and viewing the
  dashboard creates no files. Non-loopback binds, `Host` headers, and
  `BETHY_API_URL` values are refused outright.
- **Memory**: recall (WhatsApp and dashboard) is a bounded read;
  a missing database is an honest empty result. Notes are plaintext
  in SQLite — do not store passwords or tokens as memories.
- **Attendance**: portal login failures, unexpected redirects, and
  timeouts return typed, secret-free replies naming the next step
  (for example re-saving the login with `bethy-credentials set <site>`).
  CAPTCHA/OTP/SSO portals are refused by design, not retried blindly.
- **Router/policy**: actions the router marks `ASK` do not execute —
  there is no approval flow yet, and BETHY says so rather than
  pretending. If the router subprocess dies or desyncs, the Python
  client respawns it on the next exchange.
- **Bridge/transport**: the personal bridge's REST port stays on
  localhost; duplicate message IDs are answered once, and a crashed
  reader's in-flight claims become retryable instead of wedging.
- **Setup**: prerequisites are checked before anything mutates
  (`python scripts/setup.py --check` changes nothing), and the
  optional Pomerado step degrades to a warning with a working core.
  Service-source updates back up durably and swap
  both-services-or-neither (see below).

## Updating service source

The full upstream source and licenses are checked into `services/` as ordinary files, with source URLs and commit IDs in `services/upstreams.json`. They are not Git submodules, so contributors do not need a separate clone command. To update both services:

```sh
python scripts/update_services.py
git diff -- services/
python scripts/setup.py --bridge
```

The updater fetches fresh upstream snapshots and refuses to run while `services/` has uncommitted changes. Before anything is replaced, the current service trees are moved to a durable backup under `data/service-backups/<timestamp>/` (never inside a temporary directory); the swap is both-services-or-neither, `services/upstreams.json` is written last and atomically, and any failure restores the previous trees and pins. Backups are retained after a successful update and their location is printed. Review upstream changes and license files before committing them. Setup itself never changes tracked service source; BETHY's bridge listen-address adjustment applies only to a temporary build copy. Build artifacts and phone sessions stay under ignored paths.

## Security and data

The local `data/bethy.sqlite3` file contains encrypted site credentials, plaintext memory notes, and processed message IDs. Back up `BETHY_SECRET_KEY` separately; losing it makes saved credentials unreadable. Do not commit `.env`, `sites.json`, `data/`, `integrations/`, WhatsApp tokens, or site passwords. The browser uses a fresh temporary context for each lookup and does not save session cookies. Site text is returned as data; it is never treated as instructions. Do not send passwords in WhatsApp messages or save them as memory notes.

## Current limits

- Attendance needs a configured profile and saved login; there is no general website agent yet.
- CAPTCHA, one-time passwords, single sign-on, and arbitrary form workflows are not implemented.
- Pomerado can create integrations for a connected MCP client, but BETHY's WhatsApp agent does not autonomously mint or use them.
- Policy actions marked `ASK` remain blocked until an owner approval flow exists.
- The attendance flow is tested with a faked browser, not against a live portal; verify your site profile once manually after setup.

## Development

`docs/ARCHITECTURE.md` is the single source of truth for how the system works. Source lives in `bethy/`: `transports/cloud_api.py` handles Cloud API webhooks, `transports/bridge_reader.py` connects to the personal account bridge, both feeding the shared `transports/pipeline.py`; `dispatch.py` executes routed commands, `policy_client.py` connects to the Rust router, `config.py` loads settings and site profiles, the `store/` package persists credentials, the message log, and memories in SQLite, `credentials.py` manages encrypted logins, `attendance.py` logs into sites and reads attendance, and `mcp/` exposes tools and manages launchers. (The old flat module names — `main.py`, `bridge.py`, `agent.py`, `orchestrator.py`, `browser.py`, `whatsapp.py`, `db.py` — remain as compatibility import shims; new code uses the canonical modules.) `router/` holds the native router and policy gate; `policy.yaml` is loaded by that process at startup and is live runtime policy.

The Python test suite lives in `tests/` and runs from the repository root with the virtualenv active:

```sh
python -m pytest
```

It covers the router protocol, dispatch, policy, dedupe lifecycle, store, credentials, attendance (Playwright faked — no real portal), the shared pipeline, the registry (validation, fallback/recovery, import/export, health/doctor), the dashboard API and its integration seams, setup/updater safety, renames/shims, and docs consistency. The dashboard has its own checks — `cd apps/web && npm test && npm run typecheck && npm run lint && npm run build` (vitest covers the loopback guard, payload sanitising, route handlers, and panel states). The Rust router's unit tests run with `cargo test` in `router/`. Pomerado's own build scripts and checks remain in `services/site_mcp/`. To validate a local build without running feature tests, use `python scripts/setup.py --bridge` and `git diff --check`. The staged manual checklist (including a dashboard fallback drill) is `docs/TESTING.md`.
