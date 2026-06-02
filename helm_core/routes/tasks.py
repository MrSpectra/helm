"""/tasks CRUD + /tasks/next + /tasks/reorder."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query

from helm_core import control, directives
from helm_core.db import db
from helm_core.events import log_event
from helm_core.models import ReorderIn, TaskIn, TaskUpdate
from helm_core.services.tg_alert import send_tg_alert

router = APIRouter(tags=["tasks"])


@router.get("/tasks")
def list_tasks(
    project_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = Query(500, le=2000),
) -> list[dict]:
    q = "SELECT * FROM tasks WHERE 1=1"
    args: list[Any] = []
    if project_id is not None:
        q += " AND project_id=?"
        args.append(project_id)
    if status:
        q += " AND status=?"
        args.append(status)
    q += " ORDER BY queue_order ASC, priority ASC, id ASC LIMIT ?"
    args.append(limit)
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]


@router.post("/tasks")
async def create_task(t: TaskIn) -> dict:
    with db() as conn:
        max_order = conn.execute(
            "SELECT COALESCE(MAX(queue_order), 0) AS m FROM tasks WHERE project_id=?",
            (t.project_id,),
        ).fetchone()["m"]
        cur = conn.execute(
            """INSERT INTO tasks(
                   project_id,title,description,priority,mode,acceptance,depends_on,
                   skill_hint,queue_order,created_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                t.project_id,
                t.title,
                t.description,
                t.priority,
                t.mode,
                t.acceptance,
                t.depends_on,
                t.skill_hint or "implement",
                max_order + 10,
                time.time(),
            ),
        )
        tid = cur.lastrowid
    await log_event(
        t.project_id, tid, "task.created", {"title": t.title, "priority": t.priority}
    )
    return {"id": tid}


@router.get("/tasks/next")
async def next_task(project_id: int) -> dict:
    """Atomically pop the first task off the queue and mark it in_progress.

    Respects pause / stop-after-current state - if the loop is halted, returns
    ``{"task": None, "paused": true, "reason": "…"}`` without popping anything.
    """
    allowed, reason = control.is_allowed_to_start(project_id)
    pending_directives = directives.pending_for(project_id)
    if not allowed:
        return {
            "task": None,
            "paused": True,
            "reason": reason,
            "directives": pending_directives,
        }
    with db() as conn:
        r = conn.execute(
            """SELECT * FROM tasks
               WHERE project_id=? AND status IN ('queued','backlog')
               ORDER BY (status='queued') DESC, queue_order ASC, priority ASC, id ASC
               LIMIT 1""",
            (project_id,),
        ).fetchone()
        if not r:
            return {"task": None, "directives": pending_directives}
        now_ts = time.time()
        updated = conn.execute(
            "UPDATE tasks SET status='in_progress', started_at=? WHERE id=? AND status IN ('queued','backlog')",
            (now_ts, r["id"]),
        ).rowcount
        if not updated:
            return {"task": None, "directives": pending_directives}
        task = dict(r)
        task["status"] = "in_progress"
        task["started_at"] = now_ts
    await log_event(project_id, task["id"], "task.started", {"title": task["title"]})
    return {"task": task, "directives": pending_directives}


@router.get("/tasks/{tid}")
def get_task(tid: int) -> dict:
    with db() as conn:
        r = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    if not r:
        raise HTTPException(404, "task not found")
    return dict(r)


@router.patch("/tasks/{tid}")
async def update_task(tid: int, u: TaskUpdate) -> dict:
    fields = {k: v for k, v in u.model_dump().items() if v is not None}
    if not fields:
        return {"ok": True}
    if "status" in fields and fields["status"] in ("done", "failed"):
        fields["completed_at"] = time.time()
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE tasks SET {sets} WHERE id=?", (*fields.values(), tid))
        r = conn.execute(
            "SELECT project_id FROM tasks WHERE id=?", (tid,)
        ).fetchone()
    if r:
        await log_event(r["project_id"], tid, "task.updated", fields)
        # If task has just finished, settle any pending stop-after-current.
        if fields.get("status") in ("done", "failed"):
            settled = control.settle_stop_after_current(r["project_id"])
            for settled_pid in settled:
                await log_event(
                    settled_pid if settled_pid > 0 else None,
                    None,
                    "control.stopped",
                    {
                        "scope": "global" if settled_pid == 0 else "project",
                        "trigger_task": tid,
                    },
                )
        # check for run of failed tasks → Telegram alert
        if fields.get("status") == "failed":
            pid = r["project_id"]
            n = 5  # max_failed_in_row default
            with db() as conn2:
                recent = conn2.execute(
                    "SELECT status FROM tasks WHERE project_id=? AND status IN ('done','failed') "
                    "ORDER BY completed_at DESC LIMIT ?",
                    (pid, n),
                ).fetchall()
            if len(recent) == n and all(row["status"] == "failed" for row in recent):
                with db() as conn3:
                    proj = conn3.execute(
                        "SELECT name FROM projects WHERE id=?", (pid,)
                    ).fetchone()
                name = proj["name"] if proj else f"project #{pid}"
                await asyncio.to_thread(
                    send_tg_alert,
                    f"🚨 <b>Helm</b>: {n} задач подряд упали!\n"
                    f"Проект: {name}\nТребуется ручной разбор.",
                )
    return {"ok": True}


@router.delete("/tasks/{tid}")
async def delete_task(tid: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT project_id FROM tasks WHERE id=?", (tid,)
        ).fetchone()
        conn.execute("DELETE FROM tasks WHERE id=?", (tid,))
    if r:
        await log_event(r["project_id"], None, "task.deleted", {"id": tid})
    return {"ok": True}


@router.post("/tasks/reorder")
async def reorder_tasks(body: ReorderIn) -> dict:
    """Drag-and-drop reorder: receives full id array in the new order."""
    with db() as conn:
        for idx, tid in enumerate(body.ordered_ids):
            conn.execute(
                "UPDATE tasks SET queue_order=? WHERE id=?", ((idx + 1) * 10, tid)
            )
    await log_event(
        None, None, "tasks.reordered", {"count": len(body.ordered_ids)}
    )
    return {"ok": True}
