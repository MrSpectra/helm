"""Runtime loop-limit enforcement.

Reads thresholds from the settings store on every check, so changes take
effect without a restart. Returns (allowed, reason) the same way control.py
does — so ``control.is_allowed_to_start`` can simply chain the two.
"""
from __future__ import annotations

import time

from helm_core import settings_store
from helm_core.db import db


def check_limits(project_id: int) -> tuple[bool, str]:
    """Return (allowed, reason). Applies failure-run, hourly-rate and cooldown checks."""
    # Failure run: how many of the last N finished tasks are failed?
    max_fail = int(settings_store.get("max_failures_before_pause") or 0)
    if max_fail > 0:
        with db() as conn:
            recent = conn.execute(
                "SELECT status FROM tasks WHERE project_id=? "
                "AND status IN ('done','failed') "
                "ORDER BY completed_at DESC LIMIT ?",
                (project_id, max_fail),
            ).fetchall()
        if len(recent) == max_fail and all(r["status"] == "failed" for r in recent):
            return False, f"auto-pause: {max_fail} задач подряд упали"

    # Per-hour rate limit
    rate = int(settings_store.get("max_tasks_per_hour") or 0)
    if rate > 0:
        hour_ago = time.time() - 3600
        with db() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM tasks "
                "WHERE project_id=? AND started_at>=?",
                (project_id, hour_ago),
            ).fetchone()["c"]
        if count >= rate:
            return False, f"rate limit: {count}/{rate} задач за час"

    # Cooldown after failure
    cooldown = int(settings_store.get("cooldown_after_failure_seconds") or 0)
    if cooldown > 0:
        cutoff = time.time() - cooldown
        with db() as conn:
            last_failed = conn.execute(
                "SELECT completed_at FROM tasks "
                "WHERE project_id=? AND status='failed' "
                "ORDER BY completed_at DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        if last_failed and last_failed["completed_at"] and last_failed["completed_at"] > cutoff:
            remaining = int(last_failed["completed_at"] + cooldown - time.time())
            if remaining > 0:
                return False, f"cooldown после фейла: ещё {remaining}с"

    return True, ""
