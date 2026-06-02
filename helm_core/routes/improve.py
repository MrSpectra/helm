"""/projects/{pid}/improve — Auto-Improve API.

Endpoints:
  POST /projects/{pid}/improve/start      {mode, max_cycles}  — запустить цикл
  POST /projects/{pid}/improve/stop                         — остановить активный
  POST /projects/{pid}/improve/apply      {run_id, approved_ids?, rejected_ids?}
                                                             — применить одобренные
  GET  /projects/{pid}/improve/runs       ?limit=50
  GET  /projects/{pid}/improve/proposals  ?run_id=...&status=...
  GET  /projects/{pid}/improve/latest                       — последний run + его предложения

  POST /improve/{iid}/approve             — одобрить
  POST /improve/{iid}/reject              — отклонить
  PATCH /improve/{iid}                    {title, description, user_note}

Авто-режим запускает ``auto_improve.run_background`` в BackgroundTask.
Controlled — делает один цикл и останавливается с ``awaiting_review``.
"""
from __future__ import annotations

import asyncio
import time
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from helm_core.db import db
from helm_core.events import log_event
from helm_core.services import auto_improve

router = APIRouter(tags=["improve"])


class StartIn(BaseModel):
    mode: str = "controlled"           # controlled | auto
    max_cycles: int = 1                # 1 | N | -1 (до лимита)
    focus_hint: str = ""               # подсказка для Claude ("сосредоточься на X")
    focus_categories: list[str] = []   # приоритетные категории (пусто = все)


class ApplyIn(BaseModel):
    run_id: int
    approved_ids: list[int] = []   # если указано — эти одобряем ДО конверсии
    rejected_ids: list[int] = []   # отклонить
    continue_cycle: bool = False   # в controlled режиме: запустить следующий цикл?


class PatchIn(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    user_note: Optional[str] = None
    category: Optional[str] = None
    impact: Optional[int] = None
    effort: Optional[int] = None


# ── RUNS ─────────────────────────────────────────────────────────────────
@router.post("/projects/{pid}/improve/start")
async def start(pid: int, body: StartIn, tasks: BackgroundTasks) -> dict:
    """Создать run и запустить цикл.

    controlled → один цикл, остановка awaiting_review.
    auto       → цикл в фоне (max_cycles).
    """
    with db() as conn:
        proj = conn.execute(
            "SELECT id, name FROM projects WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
    if not proj:
        raise HTTPException(404, "project not found")

    mode = body.mode if body.mode in ("controlled", "auto") else "controlled"
    try:
        mc = int(body.max_cycles)
    except (TypeError, ValueError):
        mc = 1

    await log_event(pid, None, "improve.start", {"mode": mode, "max_cycles": mc})

    focus_hint = (body.focus_hint or "").strip()
    focus_cats = ",".join(c for c in body.focus_categories if c)

    if mode == "controlled":
        # один цикл прямо здесь, в BackgroundTask чтобы не задерживать ответ
        run_id = auto_improve.start_run(pid, mode, mc,
                                        focus_hint=focus_hint, focus_categories=focus_cats)
        tasks.add_task(_controlled_one_cycle, pid, run_id)
        return {"ok": True, "run_id": run_id, "mode": mode, "status": "running"}
    else:
        tasks.add_task(auto_improve.run_background, pid, mode, mc, focus_hint, focus_cats)
        return {"ok": True, "mode": mode, "status": "queued"}


async def _controlled_one_cycle(pid: int, run_id: int) -> None:
    """Чтобы исключения в BackgroundTask не пропадали молча."""
    try:
        with db() as conn:
            run = conn.execute("SELECT * FROM improve_runs WHERE id=?", (run_id,)).fetchone()
        cycle = int(run["cycle_num"]) if run else 1
        await auto_improve.execute_cycle(pid, run_id, "controlled", cycle)
    except Exception as e:  # noqa: BLE001
        auto_improve.update_run(run_id, status="failed", error=str(e)[:500])
        await log_event(pid, None, "improve.cycle_failed", {"run_id": run_id, "error": str(e)})


@router.post("/projects/{pid}/improve/stop")
async def stop(pid: int) -> dict:
    """Пометить все активные runs как stopped."""
    with db() as conn:
        cur = conn.execute(
            "UPDATE improve_runs SET status='stopped', ended_at=? "
            "WHERE project_id=? AND status IN ('running','awaiting_review','applying')",
            (time.time(), pid),
        )
        n = int(cur.rowcount or 0)
    await log_event(pid, None, "improve.stopped", {"stopped_runs": n})
    return {"ok": True, "stopped": n}


@router.get("/projects/{pid}/improve/runs")
def runs(pid: int, limit: int = 50) -> dict:
    return {"runs": auto_improve.list_runs(pid, limit)}


@router.get("/projects/{pid}/improve/proposals")
def proposals(pid: int, run_id: Optional[int] = None, status: Optional[str] = None) -> dict:
    return {"items": auto_improve.list_proposals(pid, run_id, status)}


@router.get("/projects/{pid}/improve/latest")
def latest(pid: int) -> dict:
    """Последний run + его предложения. Удобно для фронта при открытии вкладки."""
    runs_ = auto_improve.list_runs(pid, 1)
    if not runs_:
        return {"run": None, "items": []}
    r = runs_[0]
    return {"run": r, "items": auto_improve.list_proposals(pid, r["id"])}


@router.get("/projects/{pid}/improve/summary")
def improve_summary(pid: int, runs_limit: int = 5) -> dict:
    """Компактный сводный обзор для бота/карточки проекта.

    Возвращает:
      - last_run: последний run (status, cycle_num, started_at, picked_count)
      - recent_runs: последние N runs (id, cycle, status, picked, ts)
      - totals: суммарные числа по категориям (proposed/applied/rejected)
      - top_applied: последние 5 применённых улучшений (title, category, decided_at)

    Один HTTP-запрос → всё что нужно показать в карточке проекта в TG-боте.
    """
    with db() as conn:
        proj = conn.execute(
            "SELECT id, name FROM projects WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
    if not proj:
        raise HTTPException(404, "project not found")

    stats = auto_improve.get_stats(pid)
    runs = auto_improve.list_runs(pid, int(runs_limit))
    last_run = runs[0] if runs else None

    with db() as conn:
        top_applied_rows = conn.execute(
            "SELECT id, title, category, decided_at, task_id "
            "FROM improvements WHERE project_id=? AND status='applied' "
            "ORDER BY decided_at DESC LIMIT 5",
            (pid,),
        ).fetchall()

    return {
        "project_id": pid,
        "last_run": last_run,
        "recent_runs": [
            {
                "id": r["id"], "cycle": r["cycle_num"], "status": r["status"],
                "picked": r["picked_count"], "generated": r["generated_count"],
                "started_at": r["started_at"], "ended_at": r.get("ended_at"),
                "mode": r["mode"],
            }
            for r in runs
        ],
        "totals": {
            "proposed": stats.get("total_generated", 0),
            "applied": stats.get("total_applied", 0),
            "approved": stats.get("total_approved", 0),
            "rejected": stats.get("total_rejected", 0),
            "deferred": stats.get("total_deferred", 0),
        },
        "top_applied": [dict(r) for r in top_applied_rows],
    }


# ── APPLY ────────────────────────────────────────────────────────────────
@router.post("/projects/{pid}/improve/apply")
async def apply(pid: int, body: ApplyIn, tasks: BackgroundTasks) -> dict:
    """Одобрить/отклонить указанные и создать задачи из всех одобренных.

    Если ``continue_cycle`` и run в режиме controlled — стартуем следующий цикл.
    """
    with db() as conn:
        run = conn.execute(
            "SELECT * FROM improve_runs WHERE id=? AND project_id=?",
            (body.run_id, pid),
        ).fetchone()
    if not run:
        raise HTTPException(404, "run not found")
    run = dict(run)

    now = time.time()
    with db() as conn:
        if body.approved_ids:
            q = "UPDATE improvements SET status='approved', decided_at=? WHERE run_id=? AND id IN (" + \
                ",".join("?" for _ in body.approved_ids) + ")"
            conn.execute(q, [now, body.run_id, *body.approved_ids])
        if body.rejected_ids:
            q = "UPDATE improvements SET status='rejected', decided_at=? WHERE run_id=? AND id IN (" + \
                ",".join("?" for _ in body.rejected_ids) + ")"
            conn.execute(q, [now, body.run_id, *body.rejected_ids])

    task_ids = auto_improve.convert_approved_to_tasks(pid, body.run_id)
    auto_improve.update_run(body.run_id, status="done")
    await log_event(pid, None, "improve.cycle_applied", {
        "run_id": body.run_id,
        "tasks_created": len(task_ids),
        "approved": len(body.approved_ids),
        "rejected": len(body.rejected_ids),
    })

    started_next = False
    if body.continue_cycle:
        mc = int(run.get("max_cycles") or 1)
        # если было -1 (до лимита) — продолжаем
        # если N>1 — продолжаем пока не упрёмся
        cycle = int(run.get("cycle_num") or 1)
        if mc < 0 or (mc > 0 and cycle < mc):
            focus_hint = (run.get("focus_hint") or "")
            focus_cats = (run.get("focus_categories") or "")
            tasks.add_task(auto_improve.run_background, pid, "controlled", mc,
                           focus_hint, focus_cats)
            started_next = True

    return {"ok": True, "task_ids": task_ids, "next_cycle_started": started_next}


# ── INDIVIDUAL proposals ─────────────────────────────────────────────────
@router.get("/projects/{pid}/improve/stats")
def stats_view(pid: int) -> dict:
    """Агрегированная статистика улучшений проекта."""
    with db() as conn:
        proj = conn.execute(
            "SELECT id FROM projects WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
    if not proj:
        raise HTTPException(404, "project not found")
    return auto_improve.get_stats(pid)


@router.post("/improve/{iid}/approve")
async def approve_one(iid: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "UPDATE improvements SET status='approved', decided_at=? "
            "WHERE id=? AND status IN ('proposed','rejected','deferred')",
            (time.time(), iid),
        )
        if r.rowcount == 0:
            raise HTTPException(404, "not found or already applied")
        proj = conn.execute(
            "SELECT project_id FROM improvements WHERE id=?", (iid,)
        ).fetchone()
    pid = proj["project_id"] if proj else None
    await log_event(pid, None, "improve.item_approved", {"id": iid})
    return {"ok": True}


@router.post("/improve/{iid}/reject")
async def reject_one(iid: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "UPDATE improvements SET status='rejected', decided_at=? "
            "WHERE id=? AND status IN ('proposed','approved','deferred')",
            (time.time(), iid),
        )
        if r.rowcount == 0:
            raise HTTPException(404, "not found or already applied")
        proj = conn.execute(
            "SELECT project_id FROM improvements WHERE id=?", (iid,)
        ).fetchone()
    pid = proj["project_id"] if proj else None
    await log_event(pid, None, "improve.item_rejected", {"id": iid})
    return {"ok": True}


@router.post("/improve/{iid}/defer")
async def defer_one(iid: int) -> dict:
    """Отложить улучшение — Claude может предложить его снова в следующих циклах."""
    with db() as conn:
        r = conn.execute(
            "UPDATE improvements SET status='deferred', decided_at=? "
            "WHERE id=? AND status IN ('proposed','approved','rejected')",
            (time.time(), iid),
        )
        if r.rowcount == 0:
            raise HTTPException(404, "not found or already applied")
        proj = conn.execute(
            "SELECT project_id FROM improvements WHERE id=?", (iid,)
        ).fetchone()
    pid = proj["project_id"] if proj else None
    await log_event(pid, None, "improve.item_deferred", {"id": iid})
    return {"ok": True}


@router.patch("/improve/{iid}")
async def patch_one(iid: int, body: PatchIn) -> dict:
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if not fields:
        return {"ok": True}
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE improvements SET {sets} WHERE id=?", (*fields.values(), iid))
        proj = conn.execute(
            "SELECT project_id FROM improvements WHERE id=?", (iid,)
        ).fetchone()
    pid = proj["project_id"] if proj else None
    await log_event(pid, None, "improve.item_edited", {"id": iid, "fields": list(fields)})
    return {"ok": True}
