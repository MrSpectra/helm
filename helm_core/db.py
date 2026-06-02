"""SQLite connection, schema, migrations and tiny helpers.

``db()`` is a contextmanager that opens a short-lived connection, commits on
success, rolls back on error, and always closes. All writes go through
``with db() as conn: ...``; readers follow the same pattern. That gives
free implicit transactions plus compatibility with multi-thread uvicorn.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Optional

from helm_core.config import DB_PATH, HELM_STORAGE


SCHEMA = r"""
CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    path        TEXT NOT NULL,
    repo_url    TEXT,
    vision      TEXT,
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    description   TEXT DEFAULT '',
    priority      INTEGER NOT NULL DEFAULT 3,   -- 1 high .. 5 low
    status        TEXT NOT NULL DEFAULT 'backlog', -- backlog|queued|in_progress|done|failed|blocked
    mode          TEXT NOT NULL DEFAULT 'hybrid', -- autopilot|pr|hybrid
    queue_order   INTEGER NOT NULL DEFAULT 0,
    depends_on    TEXT DEFAULT '',                -- csv of task ids
    acceptance    TEXT DEFAULT '',                -- критерии приёмки
    branch        TEXT,
    pr_url        TEXT,
    created_at    REAL NOT NULL,
    started_at    REAL,
    completed_at  REAL,
    error         TEXT,
    retry_count   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS commits (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id      INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    sha          TEXT NOT NULL,
    message      TEXT NOT NULL,
    files        INTEGER DEFAULT 0,
    insertions   INTEGER DEFAULT 0,
    deletions    INTEGER DEFAULT 0,
    timestamp    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    started_at    REAL NOT NULL,
    ended_at      REAL,
    tasks_done    INTEGER DEFAULT 0,
    tasks_failed  INTEGER DEFAULT 0,
    summary       TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    task_id     INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    type        TEXT NOT NULL,
    payload     TEXT DEFAULT '{}',
    timestamp   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    task_id     INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    title       TEXT NOT NULL DEFAULT '',
    body        TEXT NOT NULL DEFAULT '',
    kind        TEXT NOT NULL DEFAULT 'note',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS activity (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    task_id     INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    step        INTEGER NOT NULL DEFAULT 0,
    kind        TEXT NOT NULL,
    summary     TEXT NOT NULL DEFAULT '',
    details     TEXT DEFAULT '',
    timestamp   REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_project    ON tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_tasks_status     ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_events_ts        ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_notes_project    ON notes(project_id);
CREATE INDEX IF NOT EXISTS idx_activity_proj_ts ON activity(project_id, timestamp);
"""


_MIGRATIONS: list[tuple[int, str]] = [
    (1, 'ALTER TABLE tasks ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0'),
    (2, 'ALTER TABLE projects ADD COLUMN deleted_at REAL'),
    (3, """CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        )"""),
    (4, """CREATE TABLE IF NOT EXISTS control_state (
            project_id         INTEGER PRIMARY KEY,   -- 0 = global, >0 = per project
            paused             INTEGER NOT NULL DEFAULT 0,
            stop_after_current INTEGER NOT NULL DEFAULT 0,
            reason             TEXT    NOT NULL DEFAULT '',
            updated_at         REAL    NOT NULL
        )"""),
    (5, """CREATE TABLE IF NOT EXISTS directives (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
            text        TEXT NOT NULL,
            priority    TEXT NOT NULL DEFAULT 'steer',  -- nudge|steer|hard_stop
            status      TEXT NOT NULL DEFAULT 'pending', -- pending|consumed|dismissed
            created_at  REAL NOT NULL,
            consumed_at REAL,
            expires_at  REAL
        )"""),
    (6, 'CREATE INDEX IF NOT EXISTS idx_directives_pending ON directives(project_id, status, created_at)'),
    (7, """CREATE TABLE IF NOT EXISTS rate_limit_state (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            limited_at  REAL NOT NULL,
            reset_at    REAL,                -- epoch seconds, NULL = unknown (fallback = hourly recheck)
            source      TEXT NOT NULL DEFAULT 'claude',  -- claude|manual|api
            reason      TEXT NOT NULL DEFAULT '',
            raw         TEXT NOT NULL DEFAULT '',        -- original line/snippet that triggered detection
            cleared_at  REAL                                -- NULL = still active
        )"""),
    (8, 'CREATE INDEX IF NOT EXISTS idx_rate_limit_active ON rate_limit_state(cleared_at, reset_at)'),
    (9, 'ALTER TABLE projects ADD COLUMN parallel_limit INTEGER NOT NULL DEFAULT 1'),
    (10, "ALTER TABLE projects ADD COLUMN main_branch TEXT NOT NULL DEFAULT 'main'"),
    (11, 'ALTER TABLE tasks ADD COLUMN worker_id INTEGER'),
    (12, 'ALTER TABLE tasks ADD COLUMN worktree_path TEXT'),
    (13, 'ALTER TABLE tasks ADD COLUMN log_path TEXT'),
    (14, 'ALTER TABLE tasks ADD COLUMN merge_status TEXT'),
    (15, 'ALTER TABLE tasks ADD COLUMN merge_error TEXT'),
    (16, 'ALTER TABLE tasks ADD COLUMN stderr_tail TEXT'),
    (17, 'ALTER TABLE tasks ADD COLUMN exit_code INTEGER'),
    (18, """CREATE TABLE IF NOT EXISTS workers (
            id               INTEGER PRIMARY KEY,            -- 1..N (slot id in pool)
            status           TEXT NOT NULL DEFAULT 'idle',   -- idle|busy|stopped
            project_id       INTEGER REFERENCES projects(id) ON DELETE SET NULL,
            current_task_id  INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
            started_at       REAL NOT NULL,
            last_heartbeat   REAL NOT NULL
        )"""),
    (19, 'CREATE INDEX IF NOT EXISTS idx_workers_status ON workers(status)'),
    (20, 'CREATE INDEX IF NOT EXISTS idx_tasks_status_proj ON tasks(project_id, status, queue_order, priority)'),
    # Stage 6 - per-project run settings (START popover)
    # run_mode: autopilot (default)|review|full
    (21, "ALTER TABLE projects ADD COLUMN run_mode TEXT NOT NULL DEFAULT 'autopilot'"),
    # review_every: in run_mode='review', after N done/failed tasks auto-pause for review
    (22, 'ALTER TABLE projects ADD COLUMN review_every INTEGER NOT NULL DEFAULT 10'),
    # effort_mode: auto (Claude decides per-task)|fixed (use effort_fixed for all tasks)
    (23, "ALTER TABLE projects ADD COLUMN effort_mode TEXT NOT NULL DEFAULT 'auto'"),
    # effort_fixed: low|medium|high (only honored when effort_mode='fixed')
    (24, "ALTER TABLE projects ADD COLUMN effort_fixed TEXT NOT NULL DEFAULT 'medium'"),
    # Stage 7 - task summary (модуль "Что произошло")
    # summary: авто-сводка после завершения (хвост stdout Claude + git info)
    (25, "ALTER TABLE tasks ADD COLUMN summary TEXT"),
    # changed_files: JSON array имён файлов, тронутых в задаче
    (26, "ALTER TABLE tasks ADD COLUMN changed_files TEXT"),
    # commit_sha + commit_msg: первый коммит задачи (если был)
    (27, "ALTER TABLE tasks ADD COLUMN commit_sha TEXT"),
    (28, "ALTER TABLE tasks ADD COLUMN commit_msg TEXT"),
    # Stage 8 - Auto-Improve
    # Циклы авто-улучшений: один ряд = одна итерация анализа.
    (29, """CREATE TABLE IF NOT EXISTS improve_runs (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            cycle_num    INTEGER NOT NULL DEFAULT 1,
            mode         TEXT NOT NULL DEFAULT 'controlled',  -- controlled|auto
            max_cycles   INTEGER NOT NULL DEFAULT 1,          -- 1|N|-1(=до-лимита)
            status       TEXT NOT NULL DEFAULT 'running',
                -- running|awaiting_review|applying|done|stopped|failed|rate_limited
            started_at   REAL NOT NULL,
            ended_at     REAL,
            error        TEXT DEFAULT '',
            picked_count INTEGER NOT NULL DEFAULT 0,
            generated_count INTEGER NOT NULL DEFAULT 0
        )"""),
    (30, "CREATE INDEX IF NOT EXISTS idx_improve_runs_project ON improve_runs(project_id, started_at)"),
    # Одна строка = одно предложение улучшения.
    (31, """CREATE TABLE IF NOT EXISTS improvements (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id        INTEGER NOT NULL REFERENCES improve_runs(id) ON DELETE CASCADE,
            project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            title         TEXT NOT NULL,
            description   TEXT NOT NULL DEFAULT '',
            category      TEXT NOT NULL DEFAULT 'other',
                -- automation|ux|refactor|test|docs|perf|security|other
            impact        INTEGER NOT NULL DEFAULT 3,   -- 1 low .. 5 high
            effort        INTEGER NOT NULL DEFAULT 3,   -- 1 trivial .. 5 huge
            picked        INTEGER NOT NULL DEFAULT 0,   -- 1 если попал в выбор 3-6
            status        TEXT NOT NULL DEFAULT 'proposed',
                -- proposed|approved|rejected|applied|failed
            user_note     TEXT NOT NULL DEFAULT '',
            task_id       INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
            raw_source    TEXT NOT NULL DEFAULT '',
            created_at    REAL NOT NULL,
            decided_at    REAL
        )"""),
    (32, "CREATE INDEX IF NOT EXISTS idx_improvements_run ON improvements(run_id, status)"),
    (33, "CREATE INDEX IF NOT EXISTS idx_improvements_project ON improvements(project_id, created_at)"),
    # Guard migrations - re-apply columns that were skipped when DB was already
    # at v33 via a different migration path (older Helm builds used different
    # numbering). The init_db() handler silently ignores "duplicate column" errors.
    (34, "ALTER TABLE projects ADD COLUMN run_mode TEXT NOT NULL DEFAULT 'autopilot'"),
    (35, "ALTER TABLE projects ADD COLUMN review_every INTEGER NOT NULL DEFAULT 10"),
    (36, "ALTER TABLE projects ADD COLUMN effort_mode TEXT NOT NULL DEFAULT 'auto'"),
    (37, "ALTER TABLE projects ADD COLUMN effort_fixed TEXT NOT NULL DEFAULT 'medium'"),
    (38, "ALTER TABLE tasks ADD COLUMN summary TEXT"),
    (39, "ALTER TABLE tasks ADD COLUMN changed_files TEXT"),
    (40, "ALTER TABLE tasks ADD COLUMN commit_sha TEXT"),
    (41, "ALTER TABLE tasks ADD COLUMN commit_msg TEXT"),
    # Stage 9 - Auto-Improve focus & deferred
    (42, "ALTER TABLE improve_runs ADD COLUMN focus_hint TEXT NOT NULL DEFAULT ''"),
    (43, "ALTER TABLE improve_runs ADD COLUMN focus_categories TEXT NOT NULL DEFAULT ''"),
    # Stage 10 - token usage tracking (created on demand by worker_pool but ensure it exists)
    (44, """CREATE TABLE IF NOT EXISTS token_usage (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id        INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
            project_id     INTEGER REFERENCES projects(id) ON DELETE CASCADE,
            input_tokens   INTEGER NOT NULL DEFAULT 0,
            output_tokens  INTEGER NOT NULL DEFAULT 0,
            cached_tokens  INTEGER NOT NULL DEFAULT 0,
            cost_usd       REAL NOT NULL DEFAULT 0.0,
            ts             REAL NOT NULL
        )"""),
    (45, "CREATE INDEX IF NOT EXISTS idx_token_usage_ts ON token_usage(ts)"),
    (46, "CREATE INDEX IF NOT EXISTS idx_token_usage_project ON token_usage(project_id, ts)"),
    (47, """CREATE TABLE IF NOT EXISTS shares (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id   INTEGER REFERENCES projects(id) ON DELETE SET NULL,
        source_kind  TEXT NOT NULL DEFAULT 'project',
        source_path  TEXT,
        source_name  TEXT,
        zip_size     INTEGER DEFAULT 0,
        url          TEXT,
        status       TEXT NOT NULL DEFAULT 'pending',
        error        TEXT,
        progress     INTEGER DEFAULT 0,
        progress_msg TEXT,
        created_at   REAL NOT NULL,
        completed_at REAL
    )"""),
    (48, "CREATE INDEX IF NOT EXISTS idx_shares_project ON shares(project_id, created_at DESC)"),
    (49, "CREATE INDEX IF NOT EXISTS idx_shares_created ON shares(created_at DESC)"),
    # Bug #15 - project statuses: planned | in_review | ready | archived
    (50, "ALTER TABLE projects ADD COLUMN project_status TEXT NOT NULL DEFAULT 'planned'"),
    # Task #10052 - bugs created via Telegram bot
    (51, """CREATE TABLE IF NOT EXISTS bugs (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            title        TEXT NOT NULL,
            description  TEXT NOT NULL DEFAULT '',
            priority     TEXT NOT NULL DEFAULT 'medium',  -- critical|high|medium|low
            project_name TEXT NOT NULL DEFAULT '',
            status       TEXT NOT NULL DEFAULT 'open',    -- open|closed
            source       TEXT NOT NULL DEFAULT 'tgbot',   -- tgbot|web
            bot_bug_id   INTEGER,                         -- id в боте (bot.db)
            created_at   REAL NOT NULL,
            updated_at   REAL NOT NULL
        )"""),
    (52, "CREATE INDEX IF NOT EXISTS idx_bugs_status ON bugs(status, created_at DESC)"),
    # ── Stage 11: in-project review system (правки + Claude-runner) ────────
    # project_reviews - issue-tracker лайт внутри проекта.
    # Каждая запись = одна правка от пользователя/тестера, опционально
    # отданная Claude CLI на исполнение. Diff хранится здесь же чтобы UI
    # мог показать его без обращения к git.
    (53, """CREATE TABLE IF NOT EXISTS project_reviews (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            title         TEXT NOT NULL DEFAULT '',
            body          TEXT NOT NULL DEFAULT '',
            status        TEXT NOT NULL DEFAULT 'open',
                -- open|in_progress|awaiting_review|applied|rejected|failed
            claude_job_id TEXT,                   -- UUID, ссылка на job в памяти процесса
            log_path      TEXT,                   -- путь до лога Claude-запуска
            diff          TEXT,                   -- git diff после Claude-прогона
            commit_sha    TEXT,                   -- sha коммита если apply
            error         TEXT,                   -- человекочитаемая ошибка если failed
            cost_usd      REAL NOT NULL DEFAULT 0.0,
            input_tokens  INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            created_at    REAL NOT NULL,
            updated_at    REAL NOT NULL,
            started_at    REAL,
            ended_at      REAL
        )"""),
    (54, "CREATE INDEX IF NOT EXISTS idx_reviews_project ON project_reviews(project_id, created_at DESC)"),
    (55, "CREATE INDEX IF NOT EXISTS idx_reviews_status ON project_reviews(status, updated_at DESC)"),
    # Helm × Superpowers: skill hint drives which skill Claude invokes per task
    # design|implement|debug|verify|refactor
    (56, "ALTER TABLE tasks ADD COLUMN skill_hint TEXT NOT NULL DEFAULT 'implement'"),
    (57, """CREATE TABLE IF NOT EXISTS clients (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            contact     TEXT NOT NULL DEFAULT '',
            company     TEXT NOT NULL DEFAULT '',
            status      TEXT NOT NULL DEFAULT 'interested',
            tier        TEXT NOT NULL DEFAULT 'normal',
            price       REAL NOT NULL DEFAULT 0,
            advance     REAL NOT NULL DEFAULT 0,
            notes       TEXT NOT NULL DEFAULT '',
            project_id  INTEGER,
            created_at  REAL NOT NULL,
            updated_at  REAL NOT NULL
        )"""),
    (58, """CREATE TABLE IF NOT EXISTS deadlines (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            title       TEXT NOT NULL,
            due_at      REAL,
            tag         TEXT NOT NULL DEFAULT '',
            project_id  INTEGER,
            client_id   INTEGER,
            done        INTEGER NOT NULL DEFAULT 0,
            created_at  REAL NOT NULL
        )"""),
    (59, """CREATE TABLE IF NOT EXISTS crypto_portfolio (
            symbol      TEXT PRIMARY KEY,
            amount      REAL NOT NULL DEFAULT 0,
            alert_low   REAL,
            alert_high  REAL
        )"""),
    (60, "ALTER TABLE clients ADD COLUMN revisions_count INTEGER NOT NULL DEFAULT 0"),
    (61, """CREATE TABLE IF NOT EXISTS client_payments (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id   INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
            type        TEXT NOT NULL DEFAULT 'payment',
            amount      REAL NOT NULL DEFAULT 0,
            note        TEXT NOT NULL DEFAULT '',
            created_at  REAL NOT NULL
        )"""),
    (62, "CREATE INDEX IF NOT EXISTS idx_client_payments_client ON client_payments(client_id, created_at DESC)"),
    (63, "ALTER TABLE clients ADD COLUMN deadline_at REAL"),
    (64, "ALTER TABLE clients ADD COLUMN archived INTEGER NOT NULL DEFAULT 0"),
    # Stage 12 - Anthropic Batch API tracking
    # improve_runs gets a batch_id column so the batch_watcher can correlate results.
    (65, "ALTER TABLE improve_runs ADD COLUMN batch_id TEXT"),
    # batch_jobs: tracks async Batch API submissions for both ingest and improve.
    (66, """CREATE TABLE IF NOT EXISTS batch_jobs (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            anthropic_batch_id  TEXT NOT NULL,
            request_id          TEXT NOT NULL UNIQUE,
            job_type            TEXT NOT NULL DEFAULT 'ingest',
                -- ingest|improve
            status              TEXT NOT NULL DEFAULT 'pending',
                -- pending|processing|done|failed
            ref_id              INTEGER,
                -- improve_run_id for improve jobs, NULL for ingest
            payload_json        TEXT NOT NULL DEFAULT '{}',
            result_json         TEXT,
            error               TEXT,
            created_at          REAL NOT NULL,
            completed_at        REAL
        )"""),
    (67, "CREATE INDEX IF NOT EXISTS idx_batch_jobs_status ON batch_jobs(status, created_at)"),
    (68, "CREATE INDEX IF NOT EXISTS idx_batch_jobs_batch_id ON batch_jobs(anthropic_batch_id)"),
    (69, "ALTER TABLE clients ADD COLUMN project_folder TEXT NOT NULL DEFAULT ''"),
    (70, "CREATE INDEX IF NOT EXISTS idx_clients_project_folder ON clients(project_folder)"),
    # Referral columns on clients (guard - may already exist in some installs)
    (73, "ALTER TABLE clients ADD COLUMN referral_name TEXT NOT NULL DEFAULT ''"),
    (74, "ALTER TABLE clients ADD COLUMN referral_fee REAL NOT NULL DEFAULT 0"),
    (75, "ALTER TABLE clients ADD COLUMN referral_paid INTEGER NOT NULL DEFAULT 0"),
    # Referral per payment - attach referral to a specific payment event
    (76, "ALTER TABLE client_payments ADD COLUMN referral_name TEXT NOT NULL DEFAULT ''"),
    (77, "ALTER TABLE client_payments ADD COLUMN referral_fee REAL NOT NULL DEFAULT 0"),
    (78, """CREATE TABLE IF NOT EXISTS salary_withdrawals (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        month_key       TEXT    NOT NULL UNIQUE,
        received        REAL    NOT NULL DEFAULT 0,
        tax             REAL    NOT NULL DEFAULT 0,
        salary_a        REAL    NOT NULL DEFAULT 0,
        salary_b        REAL    NOT NULL DEFAULT 0,
        ai_cost         REAL    NOT NULL DEFAULT 0,
        referral_total  REAL    NOT NULL DEFAULT 0,
        other           REAL    NOT NULL DEFAULT 0,
        total_withdrawn REAL    NOT NULL DEFAULT 0,
        note            TEXT    NOT NULL DEFAULT '',
        manual          INTEGER NOT NULL DEFAULT 0,
        closed_at       REAL    NOT NULL,
        created_at      REAL    NOT NULL
    )"""),
    # Stage 13 - TON portfolio lots (replaces simple crypto_portfolio per-symbol rows)
    # Each lot = one buy event: amount, buy_price, currency, date, note
    (79, """CREATE TABLE IF NOT EXISTS crypto_lots (
        id          TEXT PRIMARY KEY,
        amount      REAL NOT NULL DEFAULT 0,
        buy_price   REAL NOT NULL DEFAULT 0,
        currency    TEXT NOT NULL DEFAULT 'rub',
        date        TEXT NOT NULL DEFAULT '',
        note        TEXT NOT NULL DEFAULT '',
        created_at  REAL NOT NULL
    )"""),
    (80, """CREATE TABLE IF NOT EXISTS crypto_deposits (
        id          TEXT PRIMARY KEY,
        amount      REAL NOT NULL DEFAULT 0,
        currency    TEXT NOT NULL DEFAULT 'rub',
        date        TEXT NOT NULL DEFAULT '',
        note        TEXT NOT NULL DEFAULT '',
        created_at  REAL NOT NULL
    )"""),
    # Stage 14 - Multi-coin crypto tracker
    (81, """CREATE TABLE IF NOT EXISTS crypto_coins (
        id          TEXT PRIMARY KEY,
        ticker      TEXT NOT NULL,
        name        TEXT NOT NULL,
        color       TEXT NOT NULL DEFAULT '#34D399',
        is_active   INTEGER NOT NULL DEFAULT 1,
        sort_order  INTEGER NOT NULL DEFAULT 0,
        on_exchange  INTEGER NOT NULL DEFAULT 0,
        created_at  REAL NOT NULL
    )"""),
    (82, """CREATE TABLE IF NOT EXISTS exchange_coins (
        ticker      TEXT PRIMARY KEY,
        name        TEXT,
        czk_buy     REAL,
        czk_sell    REAL,
        eur_buy     REAL,
        eur_sell    REAL,
        available   INTEGER NOT NULL DEFAULT 1,
        updated_at  INTEGER
    )"""),
    (83, "ALTER TABLE crypto_lots ADD COLUMN coin_id TEXT NOT NULL DEFAULT 'the-open-network'"),
    (84, "ALTER TABLE crypto_deposits ADD COLUMN coin_id TEXT NOT NULL DEFAULT 'the-open-network'"),
    (85, """INSERT OR IGNORE INTO crypto_coins (id, ticker, name, color, is_active, sort_order, on_exchange, created_at)
        VALUES ('the-open-network', 'TON', 'Toncoin', '#34D399', 1, 0, 1, strftime('%s','now'))"""),
    (86, """INSERT OR IGNORE INTO crypto_coins (id, ticker, name, color, is_active, sort_order, on_exchange, created_at)
VALUES
('bitcoin',      'BTC',  'Bitcoin',   '#f7931a', 1, 1,  0, strftime('%s','now')),
('ethereum',     'ETH',  'Ethereum',  '#627eea', 1, 2,  0, strftime('%s','now')),
('solana',       'SOL',  'Solana',    '#9945ff', 1, 3,  0, strftime('%s','now')),
('litecoin',     'LTC',  'Litecoin',  '#bfbbbb', 1, 4,  0, strftime('%s','now')),
('dogecoin',     'DOGE', 'Dogecoin',  '#c2a633', 1, 5,  0, strftime('%s','now')),
('ripple',       'XRP',  'Ripple',    '#006097', 1, 6,  0, strftime('%s','now')),
('cardano',      'ADA',  'Cardano',   '#0033ad', 1, 7,  0, strftime('%s','now')),
('polkadot',     'DOT',  'Polkadot',  '#e6007a', 1, 8,  0, strftime('%s','now')),
('avalanche-2',  'AVAX', 'Avalanche', '#e84142', 1, 9,  0, strftime('%s','now')),
('binancecoin',  'BNB',  'BNB',       '#f3ba2f', 1, 10, 0, strftime('%s','now')),
('tron',         'TRX',  'Tron',      '#ff0013', 0, 11, 0, strftime('%s','now')),
('chainlink',    'LINK', 'Chainlink', '#2a5ada', 0, 12, 0, strftime('%s','now'))
"""),
    # Exchange price-history cache (used by crypto_sources OHLC fetcher).
    (122, """CREATE TABLE IF NOT EXISTS coin_price_history (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker      TEXT NOT NULL,
        czk_buy     REAL,
        czk_sell    REAL,
        eur_buy     REAL,
        eur_sell    REAL,
        recorded_at INTEGER NOT NULL
    )"""),
    (123, "CREATE INDEX IF NOT EXISTS idx_cph_ticker_ts ON coin_price_history(ticker, recorded_at)"),
    (124, "CREATE UNIQUE INDEX IF NOT EXISTS idx_cph_ticker_ts_unique ON coin_price_history(ticker, recorded_at)"),
    # ── Stage 15: per-lot fee tracking + partial close support ────────────
    (128, "ALTER TABLE crypto_lots ADD COLUMN buy_fee_pct REAL DEFAULT 2.0"),
    (129, "ALTER TABLE crypto_lots ADD COLUMN sell_fee_pct REAL DEFAULT 2.0"),
    (130, "ALTER TABLE crypto_lots ADD COLUMN status TEXT DEFAULT 'open'"),
    (131, "ALTER TABLE crypto_lots ADD COLUMN closed_at INTEGER"),
    (132, "ALTER TABLE crypto_lots ADD COLUMN sell_price REAL"),
    (133, "ALTER TABLE crypto_lots ADD COLUMN sell_qty REAL DEFAULT 0"),
    (134, "ALTER TABLE crypto_lots ADD COLUMN realized_pnl_czk REAL DEFAULT 0"),
    (135, """CREATE TABLE IF NOT EXISTS crypto_closed_trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        coin_id TEXT NOT NULL,
        ticker TEXT NOT NULL,
        qty REAL NOT NULL,
        buy_price REAL NOT NULL,
        sell_price REAL NOT NULL,
        buy_currency TEXT,
        buy_fee_pct REAL,
        sell_fee_pct REAL,
        bought_at INTEGER,
        sold_at INTEGER NOT NULL,
        days_held INTEGER,
        gross_pnl_czk REAL,
        fees_paid_czk REAL,
        net_pnl_czk REAL,
        pnl_pct REAL,
        note TEXT,
        original_lot_id TEXT
    )"""),
    (136, "CREATE INDEX IF NOT EXISTS idx_closed_coin_sold ON crypto_closed_trades(coin_id, sold_at)"),

]


@contextmanager
def db():
    """Open a short-lived SQLite connection with FK enforcement.

    Commits on clean exit, rolls back on exception, always closes.
    WAL mode is set once in init_db() - no need to repeat per connection.
    """
    if HELM_STORAGE != "sqlite":
        raise RuntimeError(
            f"Storage backend '{HELM_STORAGE}' not implemented. "
            "Use HELM_STORAGE=sqlite."
        )
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Apply the base schema + all pending migrations in one shot.

    Safe to call on every boot - all DDL uses IF NOT EXISTS, migrations are
    tracked in the ``schema_version`` table and applied exactly once.
    """
    with db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")  # set once, persists in DB file
        conn.executescript(SCHEMA)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)"
        )
        row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
        current = row["v"] if row and row["v"] is not None else 0
        for ver, sql in _MIGRATIONS:
            if ver <= current:
                continue
            try:
                conn.execute(sql)
            except sqlite3.OperationalError as e:
                # ALTER TABLE may fail if column already exists - tolerate it.
                msg = str(e).lower()
                if "duplicate column" not in msg and "already exists" not in msg:
                    raise
            conn.execute("INSERT INTO schema_version(version) VALUES(?)", (ver,))
        conn.commit()


def row(r: sqlite3.Row | None) -> Optional[dict]:
    """Convert a sqlite3.Row into a plain dict, or return None."""
    return dict(r) if r else None


def get_setting(key: str, default: str = "") -> str:
    """Read a value from the settings table (used by settings_store)."""
    with db() as conn:
        r = conn.execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        ).fetchone()
    return r["value"] if r else default


def set_setting(key: str, value: str) -> None:
    """Upsert a value into the settings table."""
    with db() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
