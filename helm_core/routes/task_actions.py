"""/tasks/{tid}/retry, /tasks/{tid}/enqueue, /tasks/{tid}/cancel, /tasks/{tid}/log and /tasks/{tid}/activity.md."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse

from helm_core.db import db
from helm_core.events import log_event
from helm_core.services.worker_pool import LOGS_DIR

router = APIRouter(tags=["tasks"])


@router.post("/tasks/{tid}/enqueue")
async def enqueue_task(tid: int) -> dict:
    with db() as conn:
        conn.execute(
            "UPDATE tasks SET status='queued' "
            "WHERE id=? AND status IN ('backlog','blocked')",
            (tid,),
        )
        r = conn.execute(
            "SELECT project_id FROM tasks WHERE id=?", (tid,)
        ).fetchone()
    if r:
        await log_event(r["project_id"], tid, "task.enqueued", {})
    return {"ok": True}


@router.get("/tasks/{tid}/activity.md")
def export_task_activity_md(tid: int):
    """Export task step history as markdown (reports and retros)."""
    with db() as conn:
        task = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        if not task:
            raise HTTPException(404, "task not found")
        rows = conn.execute(
            "SELECT * FROM activity WHERE task_id=? ORDER BY timestamp ASC", (tid,)
        ).fetchall()
    t = dict(task)
    lines = [
        f"# Задача #{tid}: {t['title']}",
        f"**Статус:** {t['status']}  |  **Приоритет:** P{t['priority']}  |  "
        f"**Режим:** {t['mode']}",
        "",
    ]
    if t.get("description"):
        lines += ["## Описание", t["description"], ""]
    lines += ["## История шагов", ""]
    if not rows:
        lines.append("_Шагов не записано._")
    else:
        for r in rows:
            ts = dt.datetime.fromtimestamp(r["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")
            lines.append(f"**{ts}** `{r['kind']}` - {r['summary']}")
            if r["details"]:
                lines += ["", "```", r["details"].strip(), "```"]
            lines.append("")
    md = "\n".join(lines)
    filename = f"task-{tid}-activity.md"
    return PlainTextResponse(
        md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/tasks/{tid}/retry")
async def retry_task(tid: int) -> dict:
    """Retry a failed task. After 3 retries the task is blocked."""
    with db() as conn:
        r = conn.execute(
            "SELECT project_id, status, retry_count FROM tasks WHERE id=?", (tid,)
        ).fetchone()
        if not r:
            raise HTTPException(404, "task not found")
        if r["status"] != "failed":
            raise HTTPException(
                400, f"can only retry failed tasks, current status: {r['status']}"
            )
        new_count = (r["retry_count"] or 0) + 1
        if new_count >= 3:
            conn.execute(
                "UPDATE tasks SET status='blocked', retry_count=?, error=? WHERE id=?",
                (new_count, "retry_count >= 3: требует ручного разбора", tid),
            )
            await log_event(
                r["project_id"], tid, "task.blocked", {"reason": "retry_count >= 3"}
            )
            return {"ok": True, "status": "blocked", "retry_count": new_count}
        conn.execute(
            "UPDATE tasks SET status='queued', error=NULL, retry_count=? WHERE id=?",
            (new_count, tid),
        )
    await log_event(r["project_id"], tid, "task.retried", {"retry_count": new_count})
    return {"ok": True, "status": "queued", "retry_count": new_count}


@router.post("/tasks/{tid}/cancel")
async def cancel_task(tid: int) -> dict:
    """Cancel a running task: kill its subprocess and reset status to 'queued'."""
    from helm_core.services.worker_pool import POOL

    ok = await POOL.cancel_task(tid)
    if not ok:
        raise HTTPException(404, "task not found or not in_progress")
    return {"ok": True, "status": "queued"}


@router.post("/tasks/kill-all")
async def kill_all_tasks() -> dict:
    """Kill all in_progress tasks (cancel subprocesses) and set global pause."""
    from helm_core.services.worker_pool import POOL
    from helm_core import control

    with db() as conn:
        rows = conn.execute(
            "SELECT id FROM tasks WHERE status='in_progress'"
        ).fetchall()

    tids = [r["id"] for r in rows]
    cancelled = 0
    for tid in tids:
        try:
            ok = await POOL.cancel_task(tid)
            if ok:
                cancelled += 1
        except Exception:
            pass

    control.pause(0, reason="kill-all by user")
    await log_event(None, None, "control.kill_all", {"cancelled": cancelled, "total": len(tids)})
    return {"ok": True, "cancelled": cancelled, "total": len(tids)}


@router.post("/tasks/resume-all")
async def resume_all_tasks() -> dict:
    """Remove global pause so workers can pick up tasks again."""
    from helm_core import control
    control.resume(0)
    await log_event(None, None, "control.resume_all", {})
    return {"ok": True}


@router.get("/tasks/{tid}/log")
def get_task_log(
    tid: int,
    tail: int = Query(200, le=2000, description="Number of last lines to return"),
) -> dict:
    """Return the last N lines of the Claude log for this task."""
    log_path = LOGS_DIR / f"task-{tid}.log"
    if not log_path.exists():
        return {"lines": [], "exists": False}
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        return {"lines": lines[-tail:], "exists": True, "total_lines": len(lines)}
    except Exception as e:
        return {"lines": [f"[error reading log: {e}]"], "exists": True, "total_lines": 0}
