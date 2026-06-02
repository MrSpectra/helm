"""/projects/{pid}/reviews + /reviews/{rid}/* — встроенный issue-tracker
правок прямо в карточке проекта.

Каждая правка может быть отдана Claude CLI на исполнение (POST .../run-claude),
после чего пользователь видит diff и решает: ✅ применить (commit),
❌ откатить, или ✏ запросить изменения (повторный запуск с уточнением).
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from helm_core.db import db
from helm_core.events import log_event
from helm_core.models import ReviewIn, ReviewUpdate
from helm_core.services import reviews_runner

router = APIRouter(tags=["reviews"])


# ── Helpers ───────────────────────────────────────────────────────────────


def _now() -> float:
    return time.time()


def _project_exists(pid: int) -> bool:
    with db() as conn:
        r = conn.execute(
            "SELECT id FROM projects WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
    return bool(r)


def _row_to_view(r: dict, *, include_diff: bool = False, include_log: bool = False) -> dict:
    out = {
        "id": r["id"],
        "project_id": r["project_id"],
        "title": r.get("title") or "",
        "body": r.get("body") or "",
        "status": r.get("status") or "open",
        "claude_job_id": r.get("claude_job_id"),
        "commit_sha": r.get("commit_sha"),
        "error": r.get("error"),
        "cost_usd": float(r.get("cost_usd") or 0.0),
        "input_tokens": int(r.get("input_tokens") or 0),
        "output_tokens": int(r.get("output_tokens") or 0),
        "created_at": r.get("created_at"),
        "updated_at": r.get("updated_at"),
        "started_at": r.get("started_at"),
        "ended_at": r.get("ended_at"),
        "is_running": reviews_runner.is_running(int(r["id"])),
    }
    if include_diff:
        out["diff"] = r.get("diff") or ""
    else:
        # короткий summary diff'а для списка
        d = r.get("diff") or ""
        out["diff_lines"] = len(d.splitlines()) if d else 0
    if include_log:
        out["log_tail"] = reviews_runner.tail_log(int(r["id"]))
    return out


# ── CRUD ──────────────────────────────────────────────────────────────────


@router.get("/projects/{pid}/reviews")
def list_reviews(
    pid: int,
    status: Optional[str] = None,
    limit: int = Query(100, le=500),
) -> list[dict]:
    if not _project_exists(pid):
        raise HTTPException(404, "project not found")
    q = "SELECT * FROM project_reviews WHERE project_id=?"
    args: list = [pid]
    if status:
        q += " AND status=?"
        args.append(status)
    q += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        rows = conn.execute(q, args).fetchall()
    return [_row_to_view(dict(r)) for r in rows]


@router.post("/projects/{pid}/reviews")
async def create_review(pid: int, body: ReviewIn) -> dict:
    if not _project_exists(pid):
        raise HTTPException(404, "project not found")
    text = (body.body or "").strip()
    if not text:
        raise HTTPException(400, "body не может быть пустым")
    title = (body.title or "").strip()[:200]
    now = _now()
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO project_reviews(project_id, title, body, created_at, updated_at) "
            "VALUES (?,?,?,?,?)",
            (pid, title, text, now, now),
        )
        rid = cur.lastrowid
    await log_event(pid, None, "review.created",
                    {"review_id": rid, "title": title, "auto_run": body.auto_run})
    if body.auto_run:
        reviews_runner.kick(rid)
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM project_reviews WHERE id=?", (rid,)
        ).fetchone()
    return _row_to_view(dict(r))


@router.get("/reviews/{rid}")
def get_review(rid: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM project_reviews WHERE id=?", (rid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "review not found")
    return _row_to_view(dict(r), include_diff=True, include_log=True)


@router.patch("/reviews/{rid}")
async def update_review(rid: int, body: ReviewUpdate) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM project_reviews WHERE id=?", (rid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "review not found")

    fields: dict = {}
    if body.title is not None:
        fields["title"] = body.title.strip()[:200]
    if body.body is not None:
        fields["body"] = body.body.strip()
    if body.status is not None:
        if body.status not in (
            "open", "in_progress", "awaiting_review",
            "applied", "rejected", "failed",
        ):
            raise HTTPException(400, f"unknown status {body.status!r}")
        fields["status"] = body.status
    if fields:
        fields["updated_at"] = _now()
        sets = ", ".join(f"{k}=?" for k in fields)
        args = list(fields.values()) + [rid]
        with db() as conn:
            conn.execute(f"UPDATE project_reviews SET {sets} WHERE id=?", args)
        await log_event(r["project_id"], None, "review.updated",
                        {"review_id": rid, "fields": list(fields.keys())})
    return get_review(rid)


@router.delete("/reviews/{rid}")
async def delete_review(rid: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT project_id FROM project_reviews WHERE id=?", (rid,)
        ).fetchone()
        if not r:
            raise HTTPException(404, "review not found")
        conn.execute("DELETE FROM project_reviews WHERE id=?", (rid,))
    await log_event(r["project_id"], None, "review.deleted", {"review_id": rid})
    return {"ok": True}


# ── Claude integration ────────────────────────────────────────────────────


@router.post("/reviews/{rid}/run-claude")
async def run_claude(rid: int, body: Optional[dict] = None) -> dict:
    """Поручить правку Claude CLI. Запускает фоновую задачу.

    Body (опц.): {"extra_instruction": "уточнение"} — для повторного запуска.
    """
    body = body or {}
    extra = str(body.get("extra_instruction", "") or "").strip()
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM project_reviews WHERE id=?", (rid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "review not found")

    if reviews_runner.is_running(rid):
        return {"ok": False, "error": "уже запущена"}

    started = reviews_runner.kick(rid, extra_instruction=extra)
    if not started:
        return {"ok": False, "error": "не удалось запустить"}
    return {"ok": True, "review_id": rid, "extra": extra[:120]}


@router.post("/reviews/{rid}/cancel")
async def cancel_run(rid: int) -> dict:
    ok = reviews_runner.cancel(rid)
    if ok:
        await log_event(None, None, "review.cancelled", {"review_id": rid})
    return {"ok": ok}


@router.get("/reviews/{rid}/diff")
def get_diff(rid: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT id, project_id, status, diff FROM project_reviews WHERE id=?", (rid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "review not found")
    return {
        "id": r["id"],
        "project_id": r["project_id"],
        "status": r["status"],
        "diff": r["diff"] or "",
    }


@router.get("/reviews/{rid}/log")
def get_log(rid: int, n_bytes: int = Query(8000, le=200_000)) -> dict:
    return {"id": rid, "log": reviews_runner.tail_log(rid, n_bytes=n_bytes)}


@router.post("/reviews/{rid}/apply")
async def apply_review(rid: int) -> dict:
    res = reviews_runner.apply_review(rid)
    if res.get("ok"):
        with db() as conn:
            row = conn.execute(
                "SELECT project_id FROM project_reviews WHERE id=?", (rid,)
            ).fetchone()
            pid = row["project_id"] if row else None
        await log_event(pid, None, "review.applied",
                        {"review_id": rid, "commit_sha": res.get("commit_sha")})
    return res


@router.post("/reviews/{rid}/reject")
async def reject_review(rid: int) -> dict:
    res = reviews_runner.reject_review(rid)
    if res.get("ok"):
        with db() as conn:
            row = conn.execute(
                "SELECT project_id FROM project_reviews WHERE id=?", (rid,)
            ).fetchone()
            pid = row["project_id"] if row else None
        await log_event(pid, None, "review.rejected", {"review_id": rid})
    return res


# ── Demo (минимальная версия — показ имеющихся артефактов) ───────────────


_DEMO_CANDIDATES = (
    "demo.mp4", "demo.gif", "demo.webm", "demo.html",
    "demo/index.html", "preview.mp4", "preview.gif",
    "screenshot.png", "screenshot.jpg",
)


@router.get("/projects/{pid}/demo")
def get_demo(pid: int) -> dict:
    """Найти артефакт demo в папке проекта.

    Возвращает {"exists": bool, "path": "...", "kind": "mp4|gif|html|png|none"}.
    Если ничего не найдено — exists=False, путь не выдаётся.

    Файл отдаётся через отдельный route /projects/{pid}/demo/file.
    """
    with db() as conn:
        r = conn.execute(
            "SELECT path FROM projects WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "project not found")
    base = Path(r["path"] or "")
    if not base.exists():
        return {"exists": False, "reason": "папки проекта нет на диске"}

    for cand in _DEMO_CANDIDATES:
        p = base / cand
        if p.exists() and p.is_file():
            ext = p.suffix.lower().lstrip(".")
            return {
                "exists": True,
                "path": str(p),
                "rel": cand,
                "kind": ext or "file",
                "size": p.stat().st_size,
                "url": f"/projects/{pid}/demo/file",
            }
    return {"exists": False, "candidates": list(_DEMO_CANDIDATES)}


@router.get("/projects/{pid}/demo/file")
def get_demo_file(pid: int):
    """Отдать сам файл demo (mp4/gif/html/...)."""
    from fastapi.responses import FileResponse, Response
    with db() as conn:
        r = conn.execute(
            "SELECT path FROM projects WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "project not found")
    base = Path(r["path"] or "")
    for cand in _DEMO_CANDIDATES:
        p = base / cand
        if p.exists() and p.is_file():
            ext = p.suffix.lower().lstrip(".")
            media = {
                "mp4": "video/mp4", "webm": "video/webm",
                "gif": "image/gif", "png": "image/png", "jpg": "image/jpeg",
                "jpeg": "image/jpeg", "html": "text/html",
            }.get(ext, "application/octet-stream")
            return FileResponse(str(p), media_type=media)
    return Response(status_code=404, content="no demo")
