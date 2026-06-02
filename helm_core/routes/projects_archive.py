"""One-shot archive endpoint: snapshot всех проектов в JSON, потом soft-delete.

Используется при миграциях UI-вкладок. Перед тем как UI перестанет
показывать проекты, делаем дамп для возможного отката.

Запускается ВРУЧНУЮ через `curl -X POST http://localhost:7777/api/projects/archive-all`.
Не вызывается автоматически нигде.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi import APIRouter

from helm_core.db import db

router = APIRouter(prefix="/api/projects", tags=["projects-archive"])


@router.post("/archive-all")
def archive_all() -> dict:
    """Snapshot всех живых проектов в JSON + soft-delete."""
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM projects WHERE deleted_at IS NULL"
        ).fetchall()
        snapshot = [dict(r) for r in rows]

        backup_dir = Path.home() / ".helm" / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        path = backup_dir / f"projects-snapshot-{ts}.json"
        path.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

        now = time.time()
        conn.execute(
            "UPDATE projects SET deleted_at = ? WHERE deleted_at IS NULL",
            (now,),
        )

    return {
        "archived": len(snapshot),
        "snapshot_path": str(path),
        "ts": ts,
    }
