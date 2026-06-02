"""/commits — record and list commits."""
from __future__ import annotations

import time
from typing import Any, Optional

from fastapi import APIRouter

from helm_core.db import db
from helm_core.events import log_event
from helm_core.models import CommitIn

router = APIRouter(tags=["commits"])


@router.post("/commits")
async def record_commit(c: CommitIn) -> dict:
    with db() as conn:
        cur = conn.execute(
            """INSERT INTO commits(
                   task_id,project_id,sha,message,files,insertions,deletions,timestamp
               ) VALUES (?,?,?,?,?,?,?,?)""",
            (
                c.task_id,
                c.project_id,
                c.sha,
                c.message,
                c.files,
                c.insertions,
                c.deletions,
                time.time(),
            ),
        )
    await log_event(
        c.project_id,
        c.task_id,
        "commit",
        {"sha": c.sha[:7], "message": c.message},
    )
    return {"id": cur.lastrowid}


@router.get("/commits")
def list_commits(project_id: Optional[int] = None, limit: int = 50) -> list[dict]:
    q = "SELECT * FROM commits WHERE 1=1"
    args: list[Any] = []
    if project_id is not None:
        q += " AND project_id=?"
        args.append(project_id)
    q += " ORDER BY timestamp DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]
