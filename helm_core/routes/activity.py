"""/activity — agent step log with per-project rate limit."""
from __future__ import annotations

import time
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query

from helm_core.db import db
from helm_core.events import bus
from helm_core.models import ActivityIn

router = APIRouter(tags=["activity"])

# In-memory rate limiter: {(project_id, minute_bucket): count}
_activity_rate: dict[tuple[int, int], int] = {}
_ACTIVITY_RATE_LIMIT = 60  # max writes per minute per project


@router.post("/activity", status_code=201)
async def add_activity(a: ActivityIn) -> dict:
    """Persist one agent step. Limited to 60/minute per project."""
    bucket = int(time.time() // 60)
    key = (a.project_id, bucket)
    count = _activity_rate.get(key, 0)
    if count >= _ACTIVITY_RATE_LIMIT:
        raise HTTPException(
            429,
            f"Rate limit: max {_ACTIVITY_RATE_LIMIT} activity writes per minute per project",
        )
    _activity_rate[key] = count + 1
    # purge stale buckets (keep only current and previous minute)
    for k in list(_activity_rate):
        if k[1] < bucket - 1:
            del _activity_rate[k]

    raw = a.summary
    summary = raw[:119] + "…" if len(raw) > 120 else raw
    raw_d = a.details or ""
    details = raw_d[:2047] + "…" if len(raw_d) > 2048 else raw_d
    ts = time.time()
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO activity(project_id, task_id, step, kind, summary, details, timestamp) "
            "VALUES (?,?,?,?,?,?,?)",
            (a.project_id, a.task_id, a.step, a.kind, summary, details, ts),
        )
        row_id = cur.lastrowid
        r = conn.execute("SELECT * FROM activity WHERE id=?", (row_id,)).fetchone()
    rec = dict(r)
    await bus.publish(
        {
            "type": "activity",
            "project_id": a.project_id,
            "task_id": a.task_id,
            "payload": {
                "id": row_id,
                "kind": a.kind,
                "summary": summary,
                "step": a.step,
            },
            "ts": ts,
        }
    )
    return rec


@router.get("/activity")
def list_activity(
    project_id: Optional[int] = None,
    task_id: Optional[int] = None,
    limit: int = Query(default=100, le=500),
) -> list[dict]:
    """Activity log with optional filters."""
    q = "SELECT * FROM activity WHERE 1=1"
    args: list[Any] = []
    if project_id is not None:
        q += " AND project_id=?"
        args.append(project_id)
    if task_id is not None:
        q += " AND task_id=?"
        args.append(task_id)
    q += " ORDER BY timestamp DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]
