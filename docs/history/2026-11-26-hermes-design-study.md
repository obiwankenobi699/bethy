# BETHY Report
**BETHY = Bot for Everyday Tasks, Helping You.** A WhatsApp-driven personal AI agent. Prepared Nov 26, 2026 for Mukul Mishra.

## 1. What BETHY is
You message BETHY on WhatsApp. It plans the task, does it (web actions, tools), and replies. A guardrail layer decides what it may do alone and what needs your yes.

Decided so far:
- WhatsApp in/out: your Go `whatsapp-mcp` fork
- Agent core: Python
- Site-to-API/MCP: Pomerado (open source)
- Fallback browsing: Playwright
- Models: Ollama + Qwen locally, OpenAI API behind a flag
- UI: small web dashboard
- No Rust in v1
- v1 scope: 3-4 tasks done well + guardrails
- Roadmap (parked): payments, business automation, n8n workflow generation, finance, home sensors

## 2. What Hermes Agent is (researched)
Hermes Agent is an open-source (MIT) agent framework by Nous Research, repo `NousResearch/hermes-agent`, created July 2025 and still moving fast (releases v0.22, v0.23 in the docs I read).

What it already does:
- Runs in terminal, desktop app, web dashboard, IDEs
- One "gateway" process connects Telegram, Discord, Slack, Signal, Email, WhatsApp and many more
- WhatsApp works two ways: a built-in Baileys bridge (unofficial, personal or separate number) and an official WhatsApp Cloud API adapter
- Any model: OpenRouter, OpenAI, Anthropic, local endpoints (so Ollama/Qwen works)
- MCP server support, built-in cron scheduler, subagents, persistent memory, and self-written "skills" that improve with use
- Terminal backends: local, Docker, SSH, Modal, Daytona
- Python only, and its pyproject currently targets Python 3.14

Sources:
- https://github.com/nousresearch/hermes-agent
- https://hermes-agent.nousresearch.com/docs/user-guide/messaging
- https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/messaging/whatsapp.md
- https://raw.githubusercontent.com/NousResearch/hermes-agent/main/pyproject.toml

## 3. Verdict: should you fork Hermes and modify it directly?
**Short answer: do not fork and edit Hermes core. Either run it unmodified, or build your own thin core and use Hermes as a reference.**

Why not fork-and-modify:
1. **It already is BETHY.** WhatsApp gateway, MCP, local models, memory, scheduling, skills all exist. A fork would be a re-skin, and "I rebranded Hermes" is a weak resume line.
2. **Huge and fast-moving.** Over 54,000 open issues on GitHub and frequent releases. A fork drifts from upstream within weeks and every merge hurts.
3. **You will not learn the core.** Your stated purpose is project and education. Editing a giant codebase teaches you less than building a small loop yourself.
4. **Python 3.14 only** adds setup friction on a student laptop.
5. **WhatsApp ban risk is the same** (Baileys is unofficial), so forking buys no safety.

Pick by goal:
| Goal | Do this |
|---|---|
| A working assistant fast, little coding | Install Hermes unmodified, connect WhatsApp, add your own skills and MCP servers (incl. Pomerado). No fork. |
| A project to learn from and put on your resume | Build BETHY's own thin core (about 1,000 to 2,000 lines). Read Hermes source for ideas (gateway, skills, memory). |
| Both | Build BETHY core now. Use Hermes as a benchmark: if BETHY cannot do a task Hermes can, study how Hermes does it. |

**My recommendation: build your own thin core.** Your idea that is genuinely yours is the guardrail/"protocol" layer (what it does alone vs needs approval). Hermes does not make that central. That is the part to write and show off.

Resume note: your resume swap (Krishi Mitra to BETHY) only happens once real code is pushed. A Hermes fork with a rename will not count; a pushed working BETHY with a guardrail layer will.

## 4. Architecture (v1)
```
WhatsApp <-> Go whatsapp-mcp bridge (whatsmeow, SQLite store)
                 |  (new: bridge POSTs inbound msgs to Python via HTTP webhook)
                 v
        Python agent core (FastAPI)
          1. Inbound handler (allowlist: only your number)
          2. Planner (LLM: Ollama Qwen, or OpenAI if flag set)
          3. Guardrail layer (policy.yaml: auto / ask / deny)
          4. Tool executor (MCP client)
               - Pomerado-minted site MCPs
               - Playwright fallback
               - small local tools (reminders, notes)
          5. Approval flow: asks you on WhatsApp "Reply YES to do X"
          6. Reply sender (whatsapp-mcp send_message)
        SQLite: messages, tasks, approvals, audit log
        Web dashboard: task log, pending approvals, policy editor
```
Key design points:
- The lharries bridge stores messages in SQLite and its Python MCP server reads that DB. For a bot you want push, not polling. Easiest: poll the SQLite messages table every 1 to 2 seconds in v1, then patch the Go bridge to POST a webhook later.
- Guardrail layer sits between planner and tools, never inside the model prompt. Every tool call passes through `policy.check(tool, args)` returning `ALLOW`, `ASK`, or `DENY`.
- Writes to sites (Pomerado "write" authority), payments, sending messages to other people: always `ASK` in v1.

## 5. Recommended repos (use these, do not rebuild)
| Need | Repo | Notes |
|---|---|---|
| WhatsApp bridge | `lharries/whatsapp-mcp` (your fork) | Go + whatsmeow, SQLite, Python MCP server. Unofficial. |
| WhatsApp library choices | `tulir/whatsmeow` (Go), `WhiskeySockets/Baileys` (TS) | Comparison: https://wacrew.com.br/en/whatsapp-mcp-go-bridge-vs-baileys/ |
| Official WhatsApp alternative | WhatsApp Cloud API (Meta) | No ban risk, needs Meta business account + public webhook. Use for any non-personal deployment. |
| Site to MCP | `Pomerado/pomerado` (MIT, YC F26) | Needs Node 24, macOS/Linux, OPENAI_API_KEY to MINT only; running minted tools needs no model. |
| Browser fallback | Playwright (`playwright` Python) | Headless Chromium |
| Local LLM | Ollama + a Qwen model | Use OpenAI-compatible endpoint so one client covers both |
| MCP client in Python | official `mcp` Python SDK | Connect to Pomerado and whatsapp-mcp servers |
| Web server + dashboard | FastAPI + simple HTML/HTMX | Keep UI tiny |
| Storage | SQLite | One file, no server |
| Reference for ideas | `NousResearch/hermes-agent` | Read gateway, skills, memory modules. Do not fork. |

Caveat: Pomerado is new (created Oct 2026, 2-person YC team), so pin a version. Pomerado ran at roughly 1.8k GitHub stars when I checked; star counts for the other repos I did not verify.

## 6. Build plan
1. **Day 1-2: Echo bot.** Run the Go bridge, read inbound from SQLite, reply with the same text, allowlist your number only.
2. **Day 3-4: LLM loop.** Planner call via Ollama Qwen; `LLM_PROVIDER=ollama|openai` flag.
3. **Day 5-6: Guardrails.** `policy.yaml`, `policy.check()`, approval flow over WhatsApp, audit log.
4. **Week 2: 3-4 tasks.** Suggested: (a) reminders/notes, (b) a web lookup via Playwright, (c) one Pomerado-minted read tool for a site you use, (d) one write action that always asks first.
5. **Week 2-3: Dashboard.** Task log, approvals, policy editor.
6. **Then:** push to GitHub with README + demo video; then update resume.

## 7. Risks
- **WhatsApp ban risk.** Bridge is unofficial. Use a dedicated spare number, never bulk send, never message people who did not message first.
- **Session files = full account access.** Never commit the bridge's `store/` folder. Add to `.gitignore`.
- **Prompt injection.** Web pages and messages from others are untrusted. Only your allowlisted number can give instructions.
- **Small local models** are weak at tool calling. Expect to use the OpenAI flag for planning at first.
- **Pomerado minting costs OpenAI credits** and can perform real actions on a site while building. Use `read` unless needed.

## 8. Parked roadmap
Payments (agentic checkout), business automation (appointments, scheduling), n8n workflow generation, finance help, home sensors/gadgets. Add only after v1 works.
