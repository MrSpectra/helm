# Helm - a personal full-stack control center (demo build, anonymized)

> **Demo / portfolio build.** This is a public, anonymized copy of a working system.
> All secrets are stripped, real clients / finances / crypto balances are replaced
> with fictional demo data, and personal modules (private bots, assistants) are
> excluded entirely. The original is private.

Helm is a single-developer "mission control": a project & task orchestrator, a mini-CRM
for clients, deadline and crypto-portfolio tracking, plus integration with the Claude
Code CLI for autonomous task runs across projects. Everything runs locally on one port
(`:7777`), with all data in a single SQLite file.

---

## The problem it solves

A freelancer / indie developer has context scattered across a dozen places: tasks in
their head, clients in notes, deadlines in a calendar, AI-agent runs in a terminal.
Helm pulls it all onto one screen:

- **Projects & tasks** - queue, statuses, priorities, autonomous runs via the Claude CLI,
  parallel workers, activity log, automatic session summaries.
- **CRM** - clients, deal stages (kanban), payments, referrals, monthly rollups.
- **Deadlines** - linked to projects/clients, color-coded urgency.
- **Crypto portfolio** - lots, deposits, realized/unrealized P&L, multi-currency
  accounting (RUB/CZK), a price aggregator (CoinGecko → Binance → CryptoCompare),
  and "position in range" signals (buy/hold/sell). Empty in the demo.
- **Live dashboard** - SSE event stream, active tasks, Claude token/cost usage.

---

## Tech stack

| Layer       | Technologies |
|-------------|-----------|
| Backend     | **Python · FastAPI · uvicorn · Pydantic v2** |
| Storage     | **SQLite** (versioned migrations, WAL) |
| Frontend    | **React 18** (in-browser Babel, no bundler) + **Tailwind** |
| Realtime    | **Server-Sent Events** (in-process pub/sub) |
| Integrations| Claude Code CLI, GitHub CLI, Telegram (optional), Anthropic Batch API |

> The frontend is deliberately build-free: each `.jsx` is loaded as its own
> `<script type="text/babel">`, which keeps local setup and debugging simple.

---

## Architecture

```
helm_core/                 FastAPI backend
├── app.py                  app factory + lifespan + middleware + static
├── __main__.py             python -m helm_core  →  uvicorn on :7777
├── config.py               paths and startup-only knowledge (everything else in the DB)
├── db.py                   SQLite schema + versioned migrations + db() context
├── models.py               Pydantic request/response models
├── settings_store.py       typed runtime settings (single source of truth)
├── events.py               EventBus (SSE fan-out) + durable event log
├── routes/                 43 modules, ~200 endpoints (resilient loader)
│   ├── projects, tasks, task_actions, project_actions, sessions, directives
│   ├── clients, deadlines            ← CRM + deadlines
│   ├── crypto, crypto_coins, crypto_prices   ← portfolio + prices + signals
│   ├── ingest, improve, reviews, edits       ← AI integration (Claude CLI/Batch)
│   ├── control, rate_limit, workers, backup, restart, shutdown
│   └── health, metrics, feed, search, events, ...
└── services/               35 business-logic modules
    ├── worker_pool, claude_runner, ingest, smart_ingest, batch_*  ← task engine
    ├── crypto_sources                ← cascading price aggregator
    ├── backup, retention, timeout, rate_limit_watcher             ← background loops
    └── github_integration, terminal_launcher, finalize, ...

web/                        React frontend
├── index.html              styles (Tailwind config + large design-system CSS)
├── src/core.jsx            api client, icons, toast
├── src/components/         chrome (Sidebar/Topbar), atoms, widgets, modals
└── src/views/              dashboard, project, clients, deadlines, events, settings
```

**Key decisions:**

- **Resilient route loader** (`routes/__init__.py`): if one module fails to import,
  it's logged and skipped while the rest come up. A typo in one route won't take down
  the whole server. Status is visible at `GET /health/routes`.
- **Versioned migrations** (`db.py`): a base schema plus a list of `(version, SQL)`
  applied exactly once, idempotently, on every startup.
- **Settings as single source of truth**: everything runtime-configurable lives in a
  `settings` table; on first boot it's seeded from `HELM_*` env vars.
- **Built-in worker pool**: tasks run in parallel inside the server process itself,
  with heartbeats and rate-limit control.

---

## Run on demo data

Requires Python 3.11+.

```bash
# 1. dependencies
pip install -r requirements.txt

# 2. (optional) copy the example config
cp .env.example .env        # all optional; works without .env too

# 3. seed fictional demo data (Acme Corp, fake projects/payments)
python seed_demo.py

# 4. start the server
python -m helm_core
# → http://127.0.0.1:7777
```

Open `http://127.0.0.1:7777` to see the dashboard with demo projects, clients, and
deadlines. The crypto portfolio is empty in the demo (real holdings are not shown).

API docs (OpenAPI): `http://127.0.0.1:7777/docs`.

---

## What's stripped from this public copy

- All `.env` files and any tokens/keys - only `.env.example` with placeholders.
- The real database - replaced with the schema + `seed_demo.py` of fictional data.
- Real finances/salaries/client names - generalized (Share A/B, Acme Corp…).
- Personal crypto balances and a specific exchange integration - removed (portfolio
  logic and architecture kept, data empty).
- Personal assistant modules, persona chatbots, private paths and contacts - excluded
  entirely.

> The demo reflects the architecture and engineering decisions, not the author's
> personal data.
