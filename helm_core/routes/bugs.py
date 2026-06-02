"""/bugs CRUD — баги, созданные через Telegram-бот и другие источники."""
from __future__ import annotations

import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from helm_core.db import db
from helm_core.models import BugIn

router = APIRouter(tags=["bugs"])


@router.get("/bugs")
def list_bugs(
    status: Optional[str] = None,
    source: Optional[str] = None,
    limit: int = Query(200, le=1000),
) -> list[dict]:
    q = "SELECT * FROM bugs WHERE 1=1"
    args: list = []
    if status:
        q += " AND status=?"
        args.append(status)
    if source:
        q += " AND source=?"
        args.append(source)
    q += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]


@router.post("/bugs")
def create_bug(b: BugIn) -> dict:
    now = time.time()
    with db() as conn:
        cur = conn.execute(
            """INSERT INTO bugs(
                   title, description, priority, project_name,
                   status, source, bot_bug_id, created_at, updated_at
               ) VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?)""",
            (
                b.title,
                b.description,
                b.priority,
                b.project_name,
                b.source,
                b.bot_bug_id,
                now,
                now,
            ),
        )
        bid = cur.lastrowid
    return {"id": bid}


@router.get("/bugs/{bug_id}")
def get_bug(bug_id: int) -> dict:
    with db() as conn:
        row = conn.execute("SELECT * FROM bugs WHERE id=?", (bug_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Bug not found")
    return dict(row)


@router.patch("/bugs/{bug_id}")
def update_bug(bug_id: int, data: dict) -> dict:
    allowed = {"title", "description", "priority", "project_name", "status"}
    updates = {k: v for k, v in data.items() if k in allowed and v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No valid fields to update")
    updates["updated_at"] = time.time()
    set_clause = ", ".join(f"{k}=?" for k in updates)
    args = list(updates.values()) + [bug_id]
    with db() as conn:
        conn.execute(f"UPDATE bugs SET {set_clause} WHERE id=?", args)
    return {"ok": True}
