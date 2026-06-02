"""/search - naive LIKE-based search across tasks, projects, and commits."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter

from helm_core.db import db

router = APIRouter(tags=["search"])


@router.get("/search")
def search(q: str, project_id: Optional[int] = None, limit: int = 30) -> dict:
    like = f"%{q}%"
    args_base: list[Any] = [like, like]
    proj_filter = " AND t.project_id=?" if project_id else ""
    if project_id:
        args_base.append(project_id)
    with db() as conn:
        tasks = conn.execute(
            f"SELECT t.id, t.project_id, t.title, t.description, t.status, "
            f"p.name AS project "
            f"FROM tasks t JOIN projects p ON p.id=t.project_id "
            f"WHERE (t.title LIKE ? OR t.description LIKE ?){proj_filter} "
            f"ORDER BY t.id DESC LIMIT ?",
            (*args_base, limit),
        ).fetchall()
        args_c: list[Any] = [like, like]
        proj_filter_c = " AND c.project_id=?" if project_id else ""
        if project_id:
            args_c.append(project_id)
        commits = conn.execute(
            f"SELECT c.sha, c.message, c.timestamp, p.name AS project "
            f"FROM commits c JOIN projects p ON p.id=c.project_id "
            f"WHERE (c.sha LIKE ? OR c.message LIKE ?){proj_filter_c} "
            f"ORDER BY c.timestamp DESC LIMIT ?",
            (*args_c, limit),
        ).fetchall()
        # Search projects by name/path (only non-deleted)
        projects = conn.execute(
            "SELECT id, name, path, project_status, active_task "
            "FROM projects "
            "WHERE (name LIKE ? OR path LIKE ?) AND deleted_at IS NULL "
            "ORDER BY id DESC LIMIT ?",
            (like, like, limit),
        ).fetchall()
    return {
        "tasks": [dict(r) for r in tasks],
        "commits": [dict(r) for r in commits],
        "projects": [dict(r) for r in projects],
    }
