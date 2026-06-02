"""Static configuration - paths and startup-only knobs.

Only values that **must** be known before the DB is opened live here
(filesystem paths, storage backend selector, auth token, app version).
Everything else is a *runtime setting* in the SQLite ``settings`` table,
accessed via ``helm_core.settings_store``. On first launch, matching
ENV vars are copied into the settings table automatically.
"""
from __future__ import annotations

import os
from pathlib import Path

# ─── Paths ────────────────────────────────────────────────────
DATA_DIR: Path = Path(os.environ.get("HELM_HOME", Path.home() / ".helm"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH: Path = DATA_DIR / "helm.db"
BACKUP_DIR: Path = DATA_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

# core/ (where helm_core/ lives as a sibling of helm_desktop.py etc.)
CORE_DIR: Path = Path(__file__).resolve().parent.parent
# web/ is served as static dashboard
WEB_DIR: Path = CORE_DIR / "web"
# inbox/ - drop-folder for .md/.txt/.json auto-ingest
INBOX_DIR: Path = CORE_DIR / "inbox"
INBOX_DONE: Path = INBOX_DIR / "done"
INBOX_DIR.mkdir(parents=True, exist_ok=True)
INBOX_DONE.mkdir(parents=True, exist_ok=True)
# template/ lives one level up (in the project root alongside core/)
TEMPLATE_DIR: Path = CORE_DIR.parent / "template"

# ─── App ──────────────────────────────────────────────────────
HELM_VERSION: str = "4.2.0"

# ─── Storage backend switch (currently only sqlite is implemented) ────
HELM_STORAGE: str = os.environ.get("HELM_STORAGE", "sqlite").lower()
HELM_SUPABASE_URL: str = os.environ.get("HELM_SUPABASE_URL", "")
HELM_SUPABASE_KEY: str = os.environ.get("HELM_SUPABASE_KEY", "")

# ─── Auth (token stays env-only - secret, must be known before DB opens) ──
HELM_TOKEN: str = os.environ.get("HELM_TOKEN", "")

# ─── Bind address (env-only - must be set before uvicorn starts) ──
HELM_HOST: str = os.environ.get("HELM_HOST", "127.0.0.1")
HELM_PORT: int = int(os.environ.get("HELM_PORT", "7777"))

# ─── Chat context window ───────────────────────────────────────
# При превышении порога история обрезается до HELM_KEEP_CONTEXT_MESSAGES.
MAX_CONTEXT_MESSAGES: int = int(os.environ.get("HELM_MAX_CONTEXT_MESSAGES", "20"))
KEEP_CONTEXT_MESSAGES: int = int(os.environ.get("HELM_KEEP_CONTEXT_MESSAGES", "15"))

# ─── Service paths (override via ENV) ─────────────────────────
# Demo defaults are relative to the user's home dir. Override with HELM_* env
# vars (see .env.example) to point at real integration targets.
BOT_DIR: Path = Path(
    os.environ.get("HELM_BOT_DIR", str(Path.home() / "HelmProjects" / "telegram-bot"))
)
BOT_DB_PATH: Path = Path(
    os.environ.get("HELM_BOT_DB", str(BOT_DIR / "bot.db"))
)
ARCHIVE_DIR: Path = Path(
    os.environ.get("HELM_ARCHIVE_DIR", str(Path.home() / "HelmArchive"))
)
