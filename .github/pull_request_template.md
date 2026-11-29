## Summary

<!-- What does this PR do, in 2-3 sentences? Link the issue / audit item / bug ID if there is one (e.g. B-03). -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor / rename (no behaviour change)
- [ ] Docs only
- [ ] Setup / tooling

## What changed

<!-- Bullet list of the concrete changes, per area (Python package, Rust router, policy.yaml, scripts, services). -->

-

## Why

<!-- The problem this solves. For bug fixes: what was broken and what the user-visible effect was. -->

## Tests

<!-- Bethy has a real test suite. State exact numbers, not "tests pass". -->

- Python: `python -m pytest -q` → __ passed, __ failed
- Rust (only if `router/` changed): `cargo test` → __ passed, __ failed
- New tests added for: <!-- list, or "none — reason" -->

## Verification

- [ ] Full test suite run locally and green
- [ ] `py_compile` / import smoke test on entry points (`bethy`, `bethy-bridge`, `bethy-credentials`, `bethy-registry`)
- [ ] If the Rust router changed: `cargo build --release` done and a live JSON-lines smoke check run against `policy.yaml`
- [ ] README / AGENTS.md / `docs/ARCHITECTURE.md` updated if commands, modules, or behaviour changed
- [ ] No secrets, credentials, or `.env` values in the diff

## Behaviour changes & compatibility

<!-- Anything a user of the WhatsApp commands would notice. Renamed modules/tools:
     are the old import paths kept as shims? Are console script names unchanged? -->

## Known limitations / follow-ups

<!-- Anything deliberately left undone, with the reason and where it is tracked. -->
