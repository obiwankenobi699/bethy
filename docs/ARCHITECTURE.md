# BETHY Architecture

This document is the single source of truth for how BETHY works.
README.md is the user manual (setup, commands, limits); AGENTS.md is
the contributor guide. If either disagrees with this file about how
the system behaves, this file wins — and the other file has a bug.

BETHY (**B**ot for **E**veryday **T**asks, **H**elping **Y**ou) is an
owner-only WhatsApp assistant for two things: attendance lookup on
configured web portals, and explicit local memory (notes the owner
tells it to remember). There is no LLM and no planner. A local-first
Next.js dashboard (`apps/web/`, see "Local dashboard" below) observes
the system on loopback; it is never in the message path.
Commands are routed deterministically.

## Message flow

```
WhatsApp message
  → one transport (Cloud API webhook OR personal bridge reader)
  → shared pipeline: owner check → dedupe claim → dispatch → reply → finish claim
  → dispatch asks the Rust router for a route + policy decision
  → ALLOW: Python executes the one action; ASK/DENY: policy reply, nothing executes
  → reply sent back through the same transport
```

## Transports and the shared pipeline

Exactly one transport is used for a given WhatsApp number — never
both at once.

- **Meta Cloud API** — `bethy/transports/cloud_api.py`. A FastAPI app
  serving `GET /webhook` (subscription verification) and
  `POST /webhook` (Meta signature verified before processing). This
  module also owns signature checking, payload parsing, and sending
  replies through the Meta API. Console script: `bethy`.
- **Personal bridge reader** — `bethy/transports/bridge_reader.py`.
  Polls the local Go bridge's SQLite database for new messages from
  the owner's linked personal account and sends replies through the
  bridge's localhost `/api/send` endpoint. The Go bridge itself is
  built from `services/whatsapp_bridge/`; this module is its reader,
  not the bridge. Console script: `bethy-bridge`.

Both transports adapt arrivals to the **one shared pipeline**,
`bethy/transports/pipeline.py` (`handle_incoming`), supplying only a
`send` callable. The pipeline owns, in order:

1. the owner check (sender number must equal `ALLOWED_NUMBER`),
2. the dedupe claim (a message ID is processed at most once; stale
   claims from a crashed process become reclaimable — see
   `bethy/store/message_log.py`),
3. dispatch (`bethy.dispatch.handle`),
4. sending the reply (truncated to the shared `MESSAGE_LIMIT` of
   4,000 characters, with one retry on transient HTTP failures), or
   the shared failure reply when processing raises,
5. finishing the dedupe claim with the outcome.

Synchronous store calls run in worker threads so they never block
the event loop.

## Dispatch

`bethy/dispatch.py` is the **one dispatch path**. It maps a routed
action to its Python implementation:

| Action | Policy label | What executes |
| --- | --- | --- |
| `help` | — (no tool) | Returns the command list |
| `reply` | — (no tool) | Returns the router's canned reply (e.g. for unrecognised input) |
| `memory.remember` | `memory.remember` | `Store.remember` (notes are 1–500 chars; a keyword heuristic refuses obvious secrets) |
| `memory.recall` | `memory.recall` | `Store.recall` (SQL-filtered search) |
| `memory.forget` | `memory.forget` | `Store.forget` |
| `attendance.check` | `attendance.read` | Saved-login lookup, then `bethy.attendance.read_attendance` |

One canonical name per user operation is used at every layer —
WhatsApp grammar, Rust action, policy label, Python, MCP. The
attendance action is `attendance.check`, gated as `attendance.read`,
because checking attendance performs a credentialled login and then
a read.

Structured callers (the MCP server) enter through
`dispatch.handle_action()` with an action name; they never fabricate
chat text to be re-parsed.

## The Rust router and policy

`router/` holds a small Rust crate, package and binary
**`bethy-router`** — a deterministic command router and policy gate.
It is not an orchestrator: it sequences nothing, executes nothing,
and plans nothing. It does three jobs, one per source file:

- `router/src/routing.rs` — the command grammar: message text →
  `{action, argument, tool}`. Attendance requires a command shape
  (`check attendance …` / `attendance …`); a question merely
  containing the word "attendance" does not trigger a login.
- `router/src/policy.rs` — the policy engine: tool label + the rules
  loaded from `policy.yaml` → `ALLOW` / `ASK` / `DENY`.
- `router/src/main.rs` — the stdio server loop only.

### Protocol

Python talks to the router through `bethy/policy_client.py`
(`PolicyClient`), which keeps one persistent `bethy-router`
subprocess and speaks **JSON lines**: one request object per line,
one response object per line.

- A routing request carries `id`, `text`, and `sites` (the
  configured site names). A tool-decision request carries `id` and
  `tool` instead — used by `PolicyClient.decision_for(tool)`, which
  is how structured callers (MCP via `dispatch.handle_action`) get a
  policy decision without fabricating chat text.
- Every response echoes the request `id`. The client checks the ID
  matches the request it sent; on a timeout, EOF, malformed
  response, or ID mismatch it terminates and respawns the subprocess
  before raising, so one bad exchange can never desync later
  requests.
- The binary path defaults to
  `router/target/release/bethy-router` and can be overridden with
  the `BETHY_ORCHESTRATOR_BIN` environment variable (the variable
  name predates the crate rename and is kept for compatibility).
  The policy path defaults to `policy.yaml` at the checkout root.

### policy.yaml is live policy

`policy.yaml`, at the repository root, is **active runtime policy**,
loaded by the router at startup — not design notes. Current rules:

```yaml
default: ASK
rules:
  - {tool: "memory.*", action: ALLOW}
  - {tool: "attendance.read", action: ALLOW}
```

A rule may only reference a tool label the router actually emits
(`memory.remember`, `memory.recall`, `memory.forget`,
`attendance.read`). Actions with no tool label (`help`, `reply`) are
always allowed and need no rule. Rules for tools that do not exist
must not be added: they advertise protection the system does not
have. Aspirational policy (payments, reminders, gating WhatsApp
sends) belongs in a design discussion, not in this file, until the
tool exists and is wired in the same change.

`ASK` means "requires approval". **No interactive approval flow is
implemented**: dispatch answers an `ASK` route with "This action
requires approval, which is not configured yet." and executes
nothing. `DENY` answers "This action is blocked by policy."

## Settings and site profiles

`bethy/config.py` holds `Settings` and `load_settings()`. Importing
the module has no side effects; entry points load settings
explicitly and pass them in. Relative paths (`data_dir`,
`sites_file`, `bridge_db`) resolve against the repository root,
never the caller's working directory. `load_sites()` parses
`sites.json` into `Site` profiles — a portal profile is a login
recipe: login URL, username/password/submit selectors, attendance
URL, and attendance selector.

## Store

`bethy/store/` is the SQLite persistence package (one database,
`data/bethy.sqlite3`), split by domain over one connection factory:

- `store/database.py` — connections, schema, migrations, file
  permissions (0600 file / 0700 directory, repaired once at open),
  WAL mode.
- `store/credentials_store.py` — encrypted site credentials
  (ciphertext only).
- `store/message_log.py` — the dedupe log: `claim_message` /
  `finish_message`, the `claimed_at` timestamp, and stale-claim
  recovery (a `processing` claim older than
  `MESSAGE_CLAIM_STALE_SECONDS` — 10 minutes — and `failed` rows are
  reclaimable; `done` rows never are).
- `store/memories.py` — explicit notes. Recall filters in SQL (one
  case-insensitive `LIKE` per query term, all terms must match,
  wildcards escaped so terms are literal), newest first, limit 10.

`Store` in `store/__init__.py` is a thin facade composing the three
sub-stores over one `Database`; existing call sites use it unchanged.
`bethy/db.py` is a compatibility shim re-exporting that same `Store`.

**Memories are stored in plaintext.** The only barrier is the
dispatch-layer keyword heuristic, which is a warning heuristic, not
a guarantee — do not store secrets as memories.

## Credentials

`bethy/credentials.py` manages site logins. Username and password
are encrypted with Fernet (`cryptography`) under `BETHY_SECRET_KEY`
from `.env` — the key lives outside SQLite — and stored as
ciphertext via the credentials store. Failures are typed:
`CredentialError` (a `ValueError` subclass) is raised for a missing
or malformed key and for a login that cannot be decrypted, with an
actionable, secret-free message (e.g. re-save with
`bethy-credentials set <site>`); no error message contains the key,
username, or password. The CLI (console script `bethy-credentials`)
rejects empty usernames/passwords and warns when the site has no
profile in `sites.json`. Credentials are only ever entered at a
local terminal, never over WhatsApp.

## Attendance

`bethy/attendance.py` — `read_attendance(site, username, password)` —
performs a credentialled **login** and then a read, using Playwright
Chromium with a fresh browser context per lookup:

- a single named timeout (`DEFAULT_TIMEOUT_MS`, 15 s) for page
  operations and navigation;
- login submission waits for navigation (an AJAX login with no
  navigation is tolerated and decided by the post-login check);
- if the password field is still visible after submitting, the
  login failed — reported immediately instead of timing out;
- a login or attendance redirect to a **different host** is refused
  before credentials are filled on the wrong site;
- browser and context are always closed;
- the result text is capped at 2,000 characters.

Every failure is a typed `AttendanceError` with a stage-specific,
secret-free message (login failed, unexpected redirect, timeout,
site unreachable), which dispatch returns to the owner as the reply.

## MCP server and registry

`bethy/mcp/server.py` is a stdio MCP server offering `list_sites`,
`check_attendance`, and `recall_memory`. Attendance and recall go
through `dispatch.handle_action()`, so they are policy-gated by the
router (`decision_for`) and return the same actionable messages as
WhatsApp; `list_sites` is a plain local read of the configured
profile names. Note the server is not "read-only" in effect:
`check_attendance` performs a credentialled login to an external
site.

`bethy/mcp/registry.py` manages `data/mcp_registry.json`, the
catalog of local MCP servers (console script `bethy-registry`, with
`list` / `show` / `export` / `import` / `sync` / `add` / `remove` /
`health` / `doctor` / `validate` / `enable` / `disable` / `trust`). `list`,
`show`, `export`, `health`, `doctor`, and `validate` are pure reads;
`list` filters by search text, enabled state, trust, tool, and
declared env names (`bethy/mcp/query.py`), and summaries withhold
launch arguments. `enable`/`disable`/`trust` are idempotent,
validated writes; the built-in entry's `builtin` trust is fixed and
unclaimable by others. `bethy/mcp/api.py` is the structured
(`ok` / `error.code`) facade the dashboard API calls — it
never raises for expected registry problems and never returns launch
arguments or secret values; `export` preserves all entry fields and makes defaults
(transport, enabled, trust) explicit. `sync` reconciles entries
managed from the Pomerado integrations directory (deletions
included), never overwrites a manually added server, and registers
nothing when no Node/mise runtime exists.

Because entries name executables, the catalog is validated like
security-sensitive configuration (`bethy/mcp/validation.py`): strict
server names, allowlisted fields, `stdio`-only transport, bounded
strings/lists, environment-variable *names* only in `requires_env`,
and rejection of plaintext secret-looking values. Invalid entries are
refused on write and treated as corruption on read. Entries carry
`enabled` and `trust` (`builtin` / `local` / `untrusted`) metadata;
legacy entries without them load with defaults applied on read.

Writes are atomic (unique temporary file + fsync + replace, mode
0600) and keep the last *good* state as `.bak` — a corrupt current
file never overwrites a good backup, the backup and any recovery
restore are written with the same atomic replace (a planted symlink
is replaced, never followed), and mutating operations serialize on a
`flock` beside the registry so concurrent read-modify-write cycles
cannot lose each other's updates. Duplicate JSON keys and invalid
UTF-8 are corruption, not last-value-wins. A corrupt,
schema-invalid, oversized, or missing registry recovers from that
last-known-good copy (logged, never silent), or is reported as an
actionable `RegistryError`, never a traceback.
`bethy/mcp/health.py` reports per-server status (command
present/executable, trust, enabled, missing declared env names,
validation issues), whether the live file is valid, whether the
backup is valid, and whether this read recovered from the backup,
plus an overall ok/degraded/error — without launching anything;
`doctor` adds actionable fix hints naming the exact command to run.

`export` validates before emitting and can write the document to a
file atomically (`--output`, mode 0600, no overwrite without
`--force`, symlink destinations refused). `import` is the reverse
and grants nothing: the document is validated whole and applied
all-or-nothing under the lock, the built-in entry cannot be
imported, conflicts (including case-only name differences) follow
`--on-conflict fail|skip|replace`, and new entries land disabled at
the caller's trust level regardless of claims in the file.

## Local dashboard

`apps/web/` is a local-first Next.js + TypeScript dashboard for Linux
and macOS (status/health, system configuration, MCP registry
list/detail, memory recall). It is an observer, never a participant:
the WhatsApp message path does not depend on it, and stopping both
dashboard processes changes nothing about command handling.

Two loopback-only processes, each defending the boundary again:

- **`bethy/ui_api.py`** (console script `bethy-ui-api`,
  `127.0.0.1:8765`) is the only bridge to Python state. It refuses
  non-loopback binds (`BETHY_UI_API_HOST`) and non-loopback `Host`
  headers (DNS-rebinding guard), serves only `GET` routes
  (`/api/health`, `/api/registry[/<name>]`, `/api/memory`,
  `/api/system`), bounds filter/query lengths, and scrubs
  filesystem-path fields from payloads. Registry data comes from
  `bethy/mcp/api.py` (launch arguments withheld, `requires_env`
  names only); memory/system payloads come from
  `bethy/ui_status.py` (SQLite opened `mode=ro` only when the
  database already exists, so viewing creates nothing; system status
  is booleans and site names only — "configured" never claims a
  service is running). Registry corruption, a missing/unreadable
  database, and an unparsable sites file are structured dashboard
  states (`ok`/`error.code`), not 500s; caller mistakes (overlong
  query/filter, unknown server, wrong method) are 400/404/405 with
  the same shape.
- **The web app** (`127.0.0.1:3100`) validates `BETHY_API_URL` as a
  loopback `http://` origin with no credentials/path/query, fetches
  with a short timeout and no caching, and re-builds every payload
  field by field (`apps/web/lib/server/bethy-api.ts`) so unknown or
  secret-shaped backend fields are dropped, not rendered. Its own
  JSON routes (`/api/status`, `/api/registry[/<name>]`, `/api/memory`,
  `/api/system`) repeat the loopback-`Host` guard and forward only
  allowlisted, bounded filters. Every panel has explicit loading,
  empty, no-match, validation, degraded, and API-unavailable states.

**Mutations stay off the dashboard — a deliberate decision, not a
missing feature.** Registry enable/disable/trust/import and memory
remember/forget remain on the `bethy-registry` CLI and WhatsApp
respectively, where the owner is already present and the validated
paths (schema check, flock, atomic write, policy gate) apply. A
browser-reachable mutation surface would need its own auth/CSRF
story for no functional gain on a single-owner local tool; if that
ever changes, mutations must go through the same validated paths,
never direct file edits. No secret values reach the browser at any
point: credentials are entered only through `bethy-credentials`.

## Setup and service updates

`scripts/setup.py` is the setup CLI and step runner; the step
implementations live in `scripts/build_steps.py`. Invocation is
unchanged: `python scripts/setup.py [--bridge]`.

- Prerequisites (Python ≥ 3.11, a Rust toolchain via mise or cargo,
  Go when `--bridge` is given) are checked **before** anything is
  mutated. `python scripts/setup.py --check` performs only this
  dry-run verification and changes nothing.
- Steps run in a fixed order (virtualenv, Python package, Chromium,
  router build, Pomerado build, optional bridge build, config,
  MCP registration) and are idempotent; a per-step report prints
  `[ok] / [skipped] / [warning] / [failed]` for each. A required
  step's failure aborts setup naming the step; the Pomerado step is
  optional — its failure is a warning and setup completes with a
  working core.
- Re-running setup preserves existing configuration: in particular a
  non-empty `BETHY_SECRET_KEY` in `.env` is never replaced.

`scripts/update_services.py` refreshes the vendored trees under
`services/` from their pinned upstreams (`services/upstreams.json`).
It refuses to run while `services/` has uncommitted changes. Fresh
upstream snapshots are staged in a temporary directory, but the only
copies of the current trees are first moved to a **durable backup**
under `data/service-backups/<UTC timestamp>/` — never inside the
temporary directory. The swap is both-services-or-neither: any
failure restores both previous trees and the previous pins, and
`services/upstreams.json` is written last, atomically. Backups are
retained after a successful update and their location is printed.

## Tests

The Python test suite lives in `tests/` (pytest, configured in
`pyproject.toml`) and runs with:

```sh
python -m pytest        # from the repository root, venv active
```

It covers, among others: the router protocol (against a fake
subprocess), routing/dispatch behaviour, policy truth (every rule in
`policy.yaml` must match a label the router emits), the dedupe
lifecycle, the store package and SQL recall, credential failure
modes, attendance failure modes (Playwright fully faked — no real
browser and no real portal), the shared pipeline, the registry, the
setup/updater safety properties, the rename/shim guarantees
(`tests/test_renames.py`), docs consistency (`tests/test_docs.py`),
and the dashboard seams (`tests/test_ui_api.py`,
`tests/test_ui_status.py`, `tests/test_dashboard_integration.py`:
registry lifecycle and recovery visible through the API, payloads
free of paths/arguments/secret values). The web app has its own
suite in `apps/web/tests/` (vitest: config/loopback guard, payload
sanitising, route handlers, states/panels) plus `npm run typecheck`,
`npm run lint`, and `npm run build`. The Rust router has its own
unit tests in `router/src/` (run with `cargo test` in `router/`).

## Compatibility shims

Piece 11 renamed the Python modules to honest names. Every old
import path still works as a thin shim re-exporting the canonical
module — no import path was removed:

| Old path | Canonical home |
| --- | --- |
| `bethy.agent` | `bethy.dispatch` |
| `bethy.orchestrator` | `bethy.policy_client` |
| `bethy.main`, `bethy.whatsapp` | `bethy.transports.cloud_api` |
| `bethy.bridge` | `bethy.transports.bridge_reader` |
| `bethy.browser` | `bethy.attendance` |
| `bethy.db` | `bethy.store` |

One shim limitation: monkeypatching a name on a shim module (e.g.
`bethy.agent`) does not affect the canonical module's internals.

Console script **names** never changed (`bethy`, `bethy-bridge`,
`bethy-credentials`, `bethy-registry`); only their target modules
moved. `bethy-ui-api` was added later for the dashboard. MCP tool
names never changed.

## History

`docs/history/2026-11-26-hermes-design-study.md` is the original
Hermes design study (formerly `REPORT_AND_HERMES_VERDICT.md` at the
repository root). It is preserved unchanged as history: several of
its decisions were later reversed or never built (it predates the
Rust router, for example), and it must not be read as current
architecture. This file supersedes it.

## Known-open items

- **B-04 (owner's Rust work):** one malformed JSON line on the
  router's stdin still terminates its main loop (`?` in `main()`).
  The Python client recovers by respawning the router on the next
  failed exchange, but the router itself should emit a per-request
  error and continue.
- **B-40 (owner's Rust work):** the router parses `policy.yaml`
  with `serde_yaml` 0.9, which is unmaintained upstream; swapping
  to a maintained fork in `router/Cargo.toml` is deliberately left
  to the owner.
- **Live attendance is not verified end-to-end.** Attendance is
  tested with Playwright fully faked. A lookup against the owner's
  real portal (real selectors, real login) remains a manual
  verification.
- **No approval flow.** As described above, `ASK` decisions return
  the "requires approval" reply and nothing executes; there is no
  interactive approve/deny exchange yet.
- **Dashboard is read-only by decision** (see "Local dashboard"):
  mutations stay on the CLI/WhatsApp; there is no browser auth story
  because there is nothing to authenticate.
- **No CAPTCHA / OTP / SSO support** in the attendance login, and
  no autonomous planning: the router is a deterministic grammar,
  and BETHY does not invoke arbitrary MCP catalog tools on its own.
