"""Directives — ad-hoc instructions for the Claude loop to pick up next iteration.

A directive is short-lived free-form text (e.g. "остановись и проверь логи",
"сначала фикс билда, потом остальное"). ``/tasks/next`` surfaces all pending
directives for that project plus any global ones, so the agent wrapper can
inject them into Claude's next prompt. Consumption is explicit: the wrapper
calls ``POST /directives/{id}/consume`` after reading one, so repeated calls
to /tasks/next still see un-handled directives.

Priorities:
    nudge      — gentle FYI, Claude may ignore
    steer      — default, Claude should take it into account
    hard_stop  — treat as urgent; typically paired with a /control/pause
"""
from __future__ import annotations

import time
from typing import Any, Optional

from helm_core.db import db, row

VALID_PRIORITIES = ("nudge", "steer", "hard_stop")
VALID_STATUSES = ("pending", "consumed", "dismissed")


def create(
    text: str,
    project_id: Optional[int] = None,
    priority: str = "steer",
    ttl_seconds: Optional[int] = None,
) -> dict:
    if priority not in VALID_PRIORITIES:
        priority = "steer"
    now = time.time()
    expires_at = now + ttl_seconds if ttl_seconds and ttl_seconds > 0 else None
    with db() as conn:
        cur = conn.execute(
            """INSERT INTO directives
                   (project_id, text, priority, status, created_at, expires_at)
               VALUES (?,?,?,?,?,?)""",
            (project_id, text.strip(), priority, "pending", now, expires_at),
        )
        did = cur.lastrowid
        r = conn.execute("SELECT * FROM directives WHERE id=?", (did,)).fetchone()
    return row(r) or {"id": did}


def list_directives(
    project_id: Optional[int] = None,
    include_consumed: bool = False,
    include_dismissed: bool = False,
    include_global: bool = True,
) -> list[dict]:
    """List directives. ``project_id=None`` returns only global; otherwise
    returns project-scoped (and, by default, also global ones)."""
    now = time.time()
    clauses: list[str] = ["(expires_at IS NULL OR expires_at > ?)"]
    args: list[Any] = [now]
    if not include_consumed and not include_dismissed:
        clauses.append("status = 'pending'")
    elif not include_consumed:
        clauses.append("status IN ('pending','dismissed')")
    elif not include_dismissed:
        clauses.append("status IN ('pending','consumed')")

    if project_id is None:
        clauses.append("project_id IS NULL")
    else:
        if include_global:
            clauses.append("(project_id = ? OR project_id IS NULL)")
            args.append(project_id)
        else:
            clauses.append("project_id = ?")
            args.append(project_id)

    q = "SELECT * FROM directives WHERE " + " AND ".join(clauses) + " ORDER BY created_at ASC"
    with db() as conn:
        rows = conn.execute(q, args).fetchall()
    return [dict(r) for r in rows]


def pending_for(project_id: int) -> list[dict]:
    """All un-consumed directives that apply to the given project (incl. global)."""
    return list_directives(project_id=project_id, include_global=True)


def get(did: int) -> Optional[dict]:
    with db() as conn:
        r = conn.execute("SELECT * FROM directives WHERE id=?", (did,)).fetchone()
    return row(r)


def consume(did: int) -> Optional[dict]:
    with db() as conn:
        conn.execute(
            "UPDATE directives SET status='consumed', consumed_at=? WHERE id=? AND status='pending'",
            (time.time(), did),
        )
    return get(did)


def dismiss(did: int) -> Optional[dict]:
    with db() as conn:
        conn.execute(
            "UPDATE directives SET status='dismissed' WHERE id=? AND status='pending'",
            (did,),
        )
    return get(did)


def update(did: int, fields: dict) -> Optional[dict]:
    if not fields:
        return get(did)
    if "status" in fields and fields["status"] not in VALID_STATUSES:
        del fields["status"]
    if "priority" in fields and fields["priority"] not in VALID_PRIORITIES:
        del fields["priority"]
    if not fields:
        return get(did)
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(
            f"UPDATE directives SET {sets} WHERE id=?", (*fields.values(), did)
        )
    return get(did)


def delete(did: int) -> bool:
    with db() as conn:
        cur = conn.execute("DELETE FROM directives WHERE id=?", (did,))
    return cur.rowcount > 0
