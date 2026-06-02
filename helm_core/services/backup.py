"""Hourly DB backup loop + helpers for manual /backup/* endpoints."""
from __future__ import annotations

import asyncio
import datetime
import shutil
from pathlib import Path

from helm_core.config import BACKUP_DIR, DB_PATH


def do_backup() -> Path:
    """Copy helm.db → backups/helm-YYYYMMDD-HH.db. Keep latest 24 files."""
    ts = datetime.datetime.now().strftime("%Y%m%d-%H")
    dest = BACKUP_DIR / f"helm-{ts}.db"
    shutil.copy2(DB_PATH, dest)
    backups = sorted(BACKUP_DIR.glob("helm-*.db"), key=lambda p: p.stat().st_mtime)
    for old in backups[:-24]:
        old.unlink(missing_ok=True)
    return dest


def restore_from(name: str) -> None:
    """Restore DB from backups/{name}. Caller validates the name."""
    src = BACKUP_DIR / name
    shutil.copy2(src, DB_PATH)


async def backup_loop() -> None:
    """Run `do_backup()` once an hour forever."""
    while True:
        await asyncio.sleep(3600)
        try:
            do_backup()
        except Exception:  # noqa: BLE001 — any failure just skips this tick
            pass
