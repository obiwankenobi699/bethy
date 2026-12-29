# Testing BETHY end to end

A step-by-step checklist for exercising the merged system on a real machine
(Arch, repo at `~/Main/Projects/bethy`). Work top to bottom; each stage ends
with a pass check. Nothing here needs a Meta Cloud API account — Stage 1 uses
a local UI and a local model, Stage 2 uses the linked-account bridge.

Architecture being tested (see `docs/ARCHITECTURE.md` for the full picture):

```
Open WebUI ──► Ollama (local model) ──► mcpo ──► bethy MCP server ──► dispatch ──► router (policy) ──► store / attendance
WhatsApp (linked account) ──► Go bridge ──► bethy-bridge ──► shared pipeline ──► dispatch ──► …
Browser (this machine) ──► apps/web dashboard ──► bethy-ui-api ──► registry / memory / system status (read-only)
```

## Stage 0 — Pull, set up, prove the suite

- [ ] `git pull` on `main` (the 2026-12-29 enhancement sprint or later).
- [ ] `python scripts/setup.py --check` — dry run; expect "Prerequisites OK",
      nothing changed. It verifies Python ≥ 3.11 and a Rust toolchain
      (cargo or mise) before anything mutates.
- [ ] `python scripts/setup.py --bridge` — full setup (bridge included).
      Expect a per-step report with no `[failed]` lines; a Pomerado
      `[warning]` is acceptable — the core still works without it.
- [ ] `python -m pytest -q` — expect **286 passed, 0 failed** (count at
      the enhancement-sprint close; it only grows — a failure matters,
      a higher pass count does not).
- [ ] `cd apps/web && npm test && npm run typecheck && npm run lint &&
      npm run build` — expect **29 vitest tests passed**, clean
      typecheck/lint, and a successful production build.
- [ ] `cargo test --manifest-path router/Cargo.toml` — expect **15 passed**
      (optional at this stage; the router binary is built by setup).

**Pass:** suite green and setup completes. If `--check` fails, fix the named
prerequisite first — do not skip ahead.

## Stage 1 — MCP features via Open WebUI + Ollama (no WhatsApp)

### 1a. Prepare bethy's data

- [ ] Create your sites file from the template: copy `sites.example.json` to
      `sites.json` and fill in your real site (login URL, attendance URL,
      selectors).
- [ ] Save the login: `.venv/bin/bethy-credentials set <site>` — enter the
      username/password at the prompt. Expect no error; a warning that the
      site has no profile means `sites.json` doesn't list it yet.
- [ ] Sanity-check the registry: `.venv/bin/bethy-registry list` (pure read,
      changes nothing), then `.venv/bin/bethy-registry health` and
      `.venv/bin/bethy-registry doctor` — expect an overall status and,
      for anything degraded, a hint naming the exact fix command.
      `.venv/bin/bethy-registry validate` schema-checks the live file.

### 1b. Start the pieces

- [ ] Ollama: `ollama pull qwen2.5:7b` (best small-model tool-calling;
      `llama3.2:3b` works on low-RAM machines but calls tools less reliably),
      then `ollama serve`.
- [ ] Expose bethy's MCP server to Open WebUI with `mcpo`:
      `uvx mcpo --port 8000 -- .venv/bin/python -m bethy.mcp.server`
      (run from the repo root so `.env` and `sites.json` are found).
      Expect mcpo to list three tools: `list_sites`, `check_attendance`,
      `recall_memory`.
- [ ] Open WebUI: `docker run -d -p 3000:8080 -e OLLAMA_BASE_URL=http://host.docker.internal:11434 --add-host=host.docker.internal:host-gateway ghcr.io/open-webui/open-webui:main`
      then open http://localhost:3000.
- [ ] In Open WebUI: confirm the Ollama model appears; add the tool server
      (Settings → Tools → add `http://host.docker.internal:8000`).

### 1c. Exercise the tools from chat

Use the qwen2.5 model with the bethy tools enabled, and try:

- [ ] "What sites are configured?" → `list_sites` runs; the reply names your
      site from `sites.json`.
- [ ] First seed a memory through WhatsApp later, or test recall empty:
      "Search my memory for exam" → `recall_memory` runs; an honest
      "no matching memories" style reply is a pass on an empty store.
- [ ] "Check my attendance for <site>" → `check_attendance` runs the full
      path: policy decision → credential decrypt → Playwright login → read.
      This is the Stage 3 test too; if it already works here, Stage 3 is a
      formality.

**Pass:** all three tools callable from Open WebUI chat, with replies in
bethy's own words (failures must be specific — see Troubleshooting).

### 1d. Local dashboard (read-only observer)

- [ ] Start the API: `.venv/bin/bethy-ui-api` (binds `127.0.0.1:8765`;
      it refuses any non-loopback `BETHY_UI_API_HOST` — try setting one
      to `0.0.0.0` once and expect a clear refusal, then unset it).
- [ ] Start the dashboard: `cd apps/web && npm run dev`, open
      <http://127.0.0.1:3100>. Expect the status page (registry health
      + system configuration panel), the registry list with filters,
      a server detail view, and `/memory` recall.
- [ ] Confirm no launch arguments, filesystem paths, site URLs, or
      secret values appear anywhere; `requires_env` shows names only.
- [ ] Fallback drill: stop `bethy-ui-api`, reload — expect an explicit
      "local API is not reachable" state naming the start command, not
      a crash. Restart it and confirm recovery on reload.
- [ ] Confirm the dashboard offers no mutation controls: registry
      enable/disable/trust stay on `bethy-registry`, memory
      remember/forget stay on WhatsApp (deliberate; see
      `docs/ARCHITECTURE.md`, "Local dashboard").

**Pass:** every panel renders or degrades explicitly, and WhatsApp
commands keep working with both dashboard processes stopped.

## Stage 2 — WhatsApp through the bridge (no Meta API)

The bridge is the WhatsApp Web-style route: a Go service paired to a
WhatsApp account as a linked device. **Use a dedicated test number.**

- [ ] Start the bridge service built by setup (in `data/bridge-runtime/`)
      and scan the QR code with the test account (WhatsApp → Linked devices).
- [ ] Start the reader: `.venv/bin/bethy-bridge`.
- [ ] From your own (allowlisted) number, message the test account: `help`
      → expect the command list back.
- [ ] `remember exam form due friday` → expect a saved confirmation.
- [ ] `recall exam` → expect the note back.
- [ ] `forget <id>` with the id from recall → expect deletion confirmed.
- [ ] Send the same message twice quickly → the duplicate must be answered
      once (dedupe). Send `help`, kill `bethy-bridge` mid-flow, restart, and
      confirm normal service resumes (claim expiry is 10 minutes).
- [ ] `is attendance compulsory tomorrow?` → expect a help-style reply,
      **not** a login attempt. (Regression test for the old substring bug.)

**Pass:** all commands behave, duplicates are not double-answered, and a
question about attendance never triggers a login.

## Stage 3 — Live attendance against the real portal

The one surface the automated tests cannot cover (Playwright is faked there).

- [ ] `check attendance <site>` via WhatsApp or Open WebUI → expect the real
      attendance text (capped at 2,000 characters).
- [ ] Wrong-password drill: re-save with a deliberately wrong password
      (`.venv/bin/bethy-credentials set <site>`), retry → expect a clear
      "login failed … re-save" reply, then restore the correct password.
- [ ] Watch for redirect behaviour: if the portal bounces to a different
      host (SSO), bethy refuses by design — that is a known limit, not a bug
      (no CAPTCHA/OTP/SSO support).

**Pass:** real attendance returned, and the failure drill produces the
specific typed error, never a stack trace or a silent nothing.

## Troubleshooting

| Symptom | Meaning / fix |
| --- | --- |
| "could not be decrypted … re-save with `bethy-credentials set <site>`" | `CredentialError`: key changed or row corrupted. Re-save the login. |
| "login failed" from attendance | Portal rejected the credentials or the form changed; check the site profile selectors in `sites.json`. |
| "unexpected redirect" | Portal sent the browser to another host; bethy refuses to fill credentials there. SSO portals are unsupported. |
| "timed out after 15s" | Portal slow or attendance element missing; check `attendance_url` and selector. |
| "This action requires approval, which is not configured yet." | Policy returned ASK. Expected for anything not ALLOW-listed in `policy.yaml`; there is no interactive approval flow yet. |
| Router stops answering entirely | Known open bug **B-04**: one malformed JSON line kills the router loop. Restart the transport; fix is on the owner's Rust list. |
| Open WebUI shows no tools | mcpo not running, wrong port, or the tool server URL not saved in Open WebUI settings. Check mcpo's startup log lists 3 tools. |
| Model answers from its head instead of calling a tool | Tool-calling is model-dependent; switch to `qwen2.5:7b` and make sure the bethy tools are enabled for the chat. |
| Dashboard says the local API is not reachable | `bethy-ui-api` is not running (or `BETHY_API_URL` points at the wrong loopback port). Start `.venv/bin/bethy-ui-api`, then reload. WhatsApp is unaffected. |
| Dashboard/API returns 403 `forbidden_host` | The request's `Host` header is not loopback — open the dashboard via `127.0.0.1`/`localhost`, never a LAN name or tunnel hostname. This is the DNS-rebinding guard working. |
| Registry health says "recovered from backup" | The live `data/mcp_registry.json` was corrupt/invalid/missing and the last-known-good `.bak` was restored. Run `bethy-registry doctor` for the fix hint; check what rewrote the file. |
| Registry health is `error` with both copies unreadable | Live file and `.bak` are both corrupt. `bethy-registry validate` names the problem; fix the JSON by hand or move both aside and re-run setup/`bethy-registry sync` to rebuild the catalog. |
| Memory page says no database / database unreadable | No database yet means nothing has been remembered (viewing never creates one). Unreadable means the SQLite file is corrupt — back it up before touching it; WhatsApp memory uses the same file. |
| System panel shows a component "not configured" | Configuration presence only — it probes nothing. Check `.env`/`sites.json` for that component; a configured component can still be stopped. |

## After testing

- File anything that surprised you as a GitHub issue with the stage number,
  the exact message you sent, and the reply you got.
- Known-open items already tracked: **B-04** (router malformed-line death),
  **B-40** (`serde_yaml` fork swap) — both Rust, owner's list.
