# BETHY local dashboard (`apps/web`)

Local-first Next.js web app for Linux and macOS — not a native desktop
app. It is an observer/control panel for the BETHY running on this
machine: registry status/health, a system configuration panel, MCP
registry list and detail views, and memory recall — with explicit
loading, empty, degraded, validation, and error states.

## Run it

Two local processes, both loopback-only:

```bash
# 1. From the repository root: the read-only localhost API (127.0.0.1:8765)
.venv/bin/bethy-ui-api

# 2. The dashboard (127.0.0.1:3100)
cd apps/web
npm install
npm run dev        # or: npm run build && npm start
```

Then open <http://127.0.0.1:3100>. If the API is not running, the
dashboard says so and tells you how to start it — the WhatsApp path
never depends on either process.

## Safety rules

- **Loopback only.** The dev/start scripts bind `127.0.0.1`; the Python
  API refuses non-loopback binds (`BETHY_UI_API_HOST`), and both the
  API and the dashboard's JSON routes reject non-loopback `Host`
  headers (DNS-rebinding guard). Nothing here is reachable from the LAN.
- **No secrets in the browser.** Payloads are registry summaries:
  launch arguments are withheld, `requires_env`/`missing_env` are
  variable *names* only, filesystem paths are scrubbed by the API, and
  the web server re-builds every payload field by field before
  rendering, dropping unknown fields. Credentials stay in the
  encrypted store and are entered only through `bethy-credentials`.
- **Read-only.** There are no mutation routes. Enable/disable and
  trust changes stay on the `bethy-registry` CLI; memory
  remember/forget stay on WhatsApp. Memory recall opens the SQLite
  file read-only and never creates the database.
- **Local config only.** `BETHY_API_URL` (see `.env.example`) may move
  the API port but must remain a loopback `http://` origin; anything
  else is a configuration error shown in the UI, never proxied to.

## Checks

```bash
npm test           # vitest: config, payload sanitising, host guard, states,
                   # memory/system normalisers and panels
npm run typecheck  # tsc --noEmit
npm run lint       # eslint (Next core-web-vitals)
npm run build      # production build
```
