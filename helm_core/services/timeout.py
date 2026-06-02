"""Move stuck `in_progress` tasks to `failed` after the configured timeout.

Timeout minutes are read from the settings store on every tick, so a change in
the UI applies without restarting the server.
"""
from __future__ import annotations

import asyncio
import time

from helm_core import settings_store
from helm_core.db import db
from helm_core.events import log_event


async def timeout_watcher() -> None:
    """Once a minute, mark in-progress tasks past their deadline as failed."""
    while True:
        await asyncio.sleep(60)
        timeout_minutes = int(settings_store.get("task_timeout_minutes") or 30)
        deadline = time.time() - timeout_minutes * 60
        with db() as conn:
            rows = conn.execute(
                "SELECT id, project_id FROM tasks "
                "WHERE status='in_progress' AND started_at < ?",
                (deadline,),
            ).fetchall()
            for r in rows:
                conn.execute(
                    "UPDATE tasks SET status='failed', error='timeout', completed_at=? "
                    "WHERE id=?",
                    (time.time(), r["id"]),
                )
        for r in rows:
            await log_event(
                r["project_id"],
                r["id"],
                "task.timeout",
                {"timeout_minutes": timeout_minutes},
            )
