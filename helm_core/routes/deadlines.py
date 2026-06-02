"""/deadlines - deadline tracking with optional Google Calendar placeholder."""
from __future__ import annotations
import time
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from helm_core.db import db

router = APIRouter(prefix="/deadlines", tags=["deadlines"])

class DeadlineIn(BaseModel):
    title: str
    due_at: Optional[float] = None
    tag: str = ""
    project_id: Optional[int] = None
    client_id: Optional[int] = None

@router.get("")
def list_deadlines(limit: int = 50, done: Optional[int] = None, today: Optional[bool] = None):
    where = "1=1"
    params: list = []
    if done is not None:
        where += " AND done=?"
        params.append(done)
    if today:
        import datetime
        now = time.time()
        start_of_today = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        end_of_today = start_of_today + 86400
        where += " AND due_at >= ? AND due_at < ?"
        params.extend([start_of_today, end_of_today])
    params.append(limit)
    with db() as conn:
        rows = conn.execute(
            f"SELECT * FROM deadlines WHERE {where} ORDER BY due_at ASC NULLS LAST, created_at ASC LIMIT ?",
            params
        ).fetchall()
    return [dict(r) for r in rows]

@router.post("")
def create_deadline(body: DeadlineIn):
    now = time.time()
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO deadlines (title,due_at,tag,project_id,client_id,done,created_at) VALUES (?,?,?,?,?,0,?)",
            (body.title, body.due_at, body.tag, body.project_id, body.client_id, now)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM deadlines WHERE id=?", (cur.lastrowid,)).fetchone()
    return dict(row)

@router.patch("/{dl_id}")
def update_deadline(dl_id: int, body: dict):
    allowed = {"title","due_at","tag","project_id","client_id","done"}
    fields = {k: v for k, v in body.items() if k in allowed}
    if not fields:
        raise HTTPException(400, "no valid fields")
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE deadlines SET {sets} WHERE id=?", (*fields.values(), dl_id))
        conn.commit()
        row = conn.execute("SELECT * FROM deadlines WHERE id=?", (dl_id,)).fetchone()
    if not row:
        raise HTTPException(404, "deadline not found")
    return dict(row)

@router.delete("/{dl_id}")
def delete_deadline(dl_id: int):
    with db() as conn:
        conn.execute("DELETE FROM deadlines WHERE id=?", (dl_id,))
        conn.commit()
    return {"ok": True}
