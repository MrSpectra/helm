"""Loop control — pause / resume / stop-after-current.

State is kept in the ``control_state`` table, with a dedicated row per
``project_id``. ``project_id = 0`` is the global switch that applies on top of
any per-project state. ``is_allowed_to_start(project_id)`` is the single
check used by ``/tasks/next`` — when it returns ``(False, reason)``, the
endpoint returns ``{"task": null, "paused": true, "reason": …}`` instead of
popping the queue.

Transition: when a task moves to ``done`` / ``failed``, call
``settle_stop_after_current(project_id)`` — if ``stop_after_current`` was set
either globally or for that project, it's flipped into a full pause.
"""
from __future__ import annotations

import time
from typing import Optional

from helm_core.db import db

GLOBAL = 0


def _row(project_id: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT project_id, paused, stop_after_current, reason, updated_at "
            "FROM control_state WHERE project_id=?",
            (project_id,),
        ).fetchone()
    if r is None:
        return {
            "project_id": project_id,
            "paused": False,
            "stop_after_current": False,
            "reason": "",
            "updated_at": 0.0,
        }
    return {
        "project_id": r["project_id"],
        "paused": bool(r["paused"]),
        "stop_after_current": bool(r["stop_after_current"]),
        "reason": r["reason"] or "",
        "updated_at": r["updated_at"],
    }


def get_state(project_id: int) -> dict:
    """Return merged state for a project (includes separate ``global`` block)."""
    local = _row(project_id) if project_id > 0 else _row(GLOBAL)
    global_row = _row(GLOBAL)
    return {
        "project_id": project_id,
        "paused": bool(local["paused"] or global_row["paused"]),
        "stop_after_current": bool(
            local["stop_after_current"] or global_row["stop_after_current"]
        ),
        "reason": local["reason"] or global_row["reason"],
        "local": local if project_id > 0 else None,
        "global": global_row,
    }


def _upsert(
    project_id: int,
    *,
    paused: Optional[bool] = None,
    stop_after_current: Optional[bool] = None,
    reason: Optional[str] = None,
) -> dict:
    current = _row(project_id)
    new_paused = current["paused"] if paused is None else paused
    new_stop = (
        current["stop_after_current"] if stop_after_current is None else stop_after_current
    )
    new_reason = current["reason"] if reason is None else reason
    with db() as conn:
        conn.execute(
            """INSERT INTO control_state
                   (project_id, paused, stop_after_current, reason, updated_at)
               VALUES (?,?,?,?,?)
               ON CONFLICT(project_id) DO UPDATE SET
                   paused             = excluded.paused,
                   stop_after_current = excluded.stop_after_current,
                   reason             = excluded.reason,
                   updated_at         = excluded.updated_at""",
            (
                project_id,
                1 if new_paused else 0,
                1 if new_stop else 0,
                new_reason,
                time.time(),
            ),
        )
    return _row(project_id)


def pause(project_id: int = GLOBAL, reason: str = "") -> dict:
    return _upsert(project_id, paused=True, stop_after_current=False, reason=reason)


def resume(project_id: int = GLOBAL) -> dict:
    return _upsert(project_id, paused=False, stop_after_current=False, reason="")


def stop_after_current(project_id: int = GLOBAL, reason: str = "") -> dict:
    return _upsert(project_id, stop_after_current=True, reason=reason)


def is_allowed_to_start(project_id: int) -> tuple[bool, str]:
    """Return (allowed, reason). Checks pause/stop state plus configured limits."""
    global_row = _row(GLOBAL)
    if global_row["paused"]:
        return False, global_row["reason"] or "globally paused"
    if global_row["stop_after_current"]:
        if _has_in_progress(None):
            return False, global_row["reason"] or "stopping after current task (global)"

    local = _row(project_id) if project_id > 0 else None
    if local and local["paused"]:
        return False, local["reason"] or "project paused"
    if local and local["stop_after_current"]:
        if _has_in_progress(project_id):
            return False, local["reason"] or "stopping after current task"

    # Claude rate-limit (global — affects every project).
    from helm_core import rate_limit

    ok, reason = rate_limit.gate()
    if not ok:
        return False, reason

    # Runtime limits (failure-run, per-hour rate, cooldown).
    # Imported locally to avoid a startup cycle via settings_store → db.
    from helm_core import limits

    if project_id > 0:
        ok, reason = limits.check_limits(project_id)
        if not ok:
            return False, reason

    return True, ""


def _has_in_progress(project_id: Optional[int]) -> bool:
    q = "SELECT 1 FROM tasks WHERE status='in_progress'"
    args: tuple = ()
    if project_id is not None:
        q += " AND project_id=?"
        args = (project_id,)
    q += " LIMIT 1"
    with db() as conn:
        return conn.execute(q, args).fetchone() is not None


def settle_stop_after_current(project_id: int) -> list[int]:
    """Called after a task finishes — flip stop_after_current → paused where relevant.

    Returns the list of control_state project_ids that were settled.
    """
    settled: list[int] = []
    # Global scope
    g = _row(GLOBAL)
    if g["stop_after_current"] and not _has_in_progress(None):
        _upsert(
            GLOBAL,
            paused=True,
            stop_after_current=False,
            reason=g["reason"] or "stopped after current task (global)",
        )
        settled.append(GLOBAL)
    # Per-project scope
    if project_id > 0:
        local = _row(project_id)
        if local["stop_after_current"] and not _has_in_progress(project_id):
            _upsert(
                project_id,
                paused=True,
                stop_after_current=False,
                reason=local["reason"] or "stopped after current task",
            )
            settled.append(project_id)
    return settled
