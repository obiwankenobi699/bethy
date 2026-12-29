# Enhancement plan — UI, registry hardening, fallbacks

Status: in progress on `enhancement/2026-12-29-ui-registry`. This note records
the decisions and the order of work so each hourly slice lands as small,
reviewable commits. `docs/ARCHITECTURE.md` remains the single source of truth
for how the system works today; this file is the plan for what changes next,
and entries move into ARCHITECTURE.md/README.md as they land.

## UI decision: local-first Next.js web app (Linux + macOS)

BETHY gets a **web app**, not a native desktop app:

- The core already runs as local services (Python dispatch, stdio MCP
  server, Rust router subprocess). A UI only needs a thin local HTTP API in
  front of those; it does not need native windowing, tray, or OS APIs.
- One Next.js codebase runs identically on Linux and macOS with
  `npm run dev` / `npm start`, no per-OS packaging, signing, or notarisation.
- A Rust desktop shell (Tauri etc.) was considered and rejected for now: the
  Rust router is the owner's manual area, and a desktop shell would couple UI
  releases to native builds for no functional gain at this stage. If a
  packaged desktop app is wanted later, the same Next.js UI can be wrapped.

Rules for the UI, from day one:

- **Localhost only.** The UI and its API bind `127.0.0.1`. Nothing in BETHY
  becomes reachable from the LAN by adding a dashboard.
- **No secrets in the browser.** The UI shows registry/health/memory status;
  credentials stay in the encrypted store and are entered only through
  `bethy-credentials`. The API never returns secret values.
- **Fallback-first states.** Every panel has an explicit empty/degraded/error
  state (registry missing, registry recovered from backup, router down,
  bridge not paired) instead of a spinner or a crash.
- **Read-mostly.** Mutations go through the same validated paths as the CLI
  (registry add/remove, memory forget), never by editing files directly.

UI slices: scaffold under `apps/web/` with a local API surface for registry
list/health and dashboard panels with the fallback states above landed in
hour 4 (below); memory recall and system status landed in hour 5.

## MCP registry hardening (hours 1–3)

The registry (`data/mcp_registry.json`) is a launch catalog: entries name
executables BETHY or an MCP client will run. It is therefore treated as
security-sensitive configuration, not a cache:

1. **Schema validation** (`bethy/mcp/validation.py`): strict server names,
   allowlisted fields, bounded strings/lists, `stdio`-only transport,
   env-var *names* only in `requires_env`, and rejection of plaintext
   secret-looking values. Invalid entries are refused on write and treated
   as corruption on read.
2. **Last-known-good fallback**: a corrupt or invalid registry recovers from
   the `.bak` copy; a missing registry with a surviving `.bak` also
   recovers. Writing never overwrites a good `.bak` with a corrupt current
   file. Recovery is logged, never silent.
3. **Health reporting** (`bethy-registry health`): per-server status
   (command present/executable, transport, trust, enabled, validation
   issues) without launching anything, plus an overall ok/degraded/error.
4. **Safe defaults + structured errors**: new entries carry explicit
   `enabled`/`trust` metadata; the CLI gains `--json` output and
   machine-readable errors while keeping the human output stable.
5. **Atomic, private writes**: temp file + fsync + `0600` + rename for
   the registry, its `.bak`, recovery restores, and export files;
   symlinks at write targets are replaced/refused, never followed.
   Mutations serialize on a `flock` so concurrent writers cannot lose
   updates.
6. **Duplicate/conflict handling**: duplicate JSON keys, case-only
   duplicate names, duplicate `requires_env`/`tools`, shell-shaped or
   relative commands, and `builtin`-trust impersonation are rejected.
7. **Import/export safety**: export validates first; import is
   all-or-nothing, cannot import the built-in, resolves conflicts by
   explicit mode, and lands new entries disabled/untrusted.
8. **Health metadata**: live-file validity, backup validity,
   recovered-from-backup, and missing declared env names (never values)
   are reported for the UI.

Trust levels: `builtin` (BETHY's own server), `local` (owner-added or
sync-discovered on this machine), `untrusted` (recorded but not launchable
until the owner promotes it). Trust is metadata for the UI/policy layer; the
registry itself still never launches servers.

## Fallbacks beyond the registry

- Router unavailable → dispatch already returns a typed, actionable reply;
  the UI surfaces router health instead of failing silently.
- Attendance portal down/changed → typed `AttendanceError` replies (existing).
- Bridge not paired / WhatsApp unreachable → transport status in UI; commands
  queue nothing and pretend nothing.
- UI/API down → WhatsApp path is unaffected; the UI is an observer/control
  panel, never in the message path.

## Regression strategy

- Every behaviour change lands with tests in the same or the immediately
  following commit; the full Python suite (148 tests at sprint start) must
  stay green before each push.
- Registry changes get adversarial tests: invalid names/fields/transports,
  secret-looking values, corrupt JSON, corrupt-and-invalid backups, missing
  file with backup, oversized files.
- Compatibility: existing registry files (pre-`enabled`/`trust`) must keep
  loading; defaults are applied on read, not forced by migration.
- Rust is not modified in this sprint (owner's manual area); router protocol
  compatibility is covered by the existing Python tests.

## Cadence

Work lands in hourly slices of focused commits on the enhancement branch,
each slice ending with a full-suite run and a progress-log update. Nothing
merges to `main` without the owner's review.

## Registry CLI/API surface (hour 3)

On top of the hour-1 hardening: search/filter queries and per-server
summaries (`bethy/mcp/query.py`, launch arguments withheld), `show`,
`enable`/`disable`/`trust` commands with builtin-trust guards, a
`doctor` command (health plus fix hints), stable error `code`s in
`--json` output, and `bethy/mcp/api.py` — the structured facade the
Next.js UI's localhost service will call. Next slice is that service
plus the UI scaffold; the registry contract it needs now exists.

## Local dashboard (hour 4)

`apps/web/` is a Next.js + TypeScript app (Linux/macOS, `npm run dev` /
`npm start`, both pinned to `127.0.0.1:3100`) with a status/health view,
MCP registry list (search/trust/enabled filters) and detail views, and
loading/empty/no-match/error/not-found fallbacks. It reads only through
`bethy/ui_api.py` (`bethy-ui-api`, `127.0.0.1:8765`): a read-only
FastAPI service over `bethy/mcp/api.py` that refuses non-loopback binds
and `Host` headers and scrubs filesystem-path fields from payloads.
The web server validates `BETHY_API_URL` as loopback-only, re-builds
every payload field by field (unknown/secret-shaped fields dropped),
and exposes loopback-guarded read-only JSON routes (`/api/status`,
`/api/registry`, `/api/registry/[name]`) with allowlisted filters.
Mutations stay on the CLI.

## Memory and system views (hour 5)

`bethy/ui_status.py` adds two read-only payload builders behind
`GET /api/memory` and `GET /api/system` on `bethy-ui-api`: bounded
memory recall (same every-term semantics as WhatsApp `recall`, SQLite
opened `mode=ro` only when the database already exists, notes
truncated for display, overlong queries rejected) and system
configuration status (attendance site names, router policy/binary
presence, bridge and Cloud API configured-or-not, storage presence —
booleans and names only, no URLs, paths, numbers, or secret values;
"configured" never claims a service is running). The dashboard gains
a `/memory` search page with empty/no-match/validation/error states,
a system panel on the status page that degrades independently of the
registry panel, loopback-guarded `/api/memory` and `/api/system`
routes, and accessibility/responsive polish (skip link, focus rings,
scrollable captioned registry table, stacking detail lists). Next
slice: guarded mutations through the same validated paths as the CLI,
plus final integration/docs.
