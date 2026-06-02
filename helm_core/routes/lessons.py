"""/lessons — create lessons and search via FTS5."""
from __future__ import annotations

import time
from typing import Optional

from fastapi import APIRouter, HTTPException

from helm_core.db import db
from helm_core.models import LessonIn

router = APIRouter(tags=["lessons"])


@router.post("/lessons")
def create_lesson(lesson: LessonIn) -> dict:
    if not lesson.content.strip():
        raise HTTPException(400, "content must not be empty")
    now = time.time()
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO lessons(project_id, task_id, content, created_at) VALUES (?,?,?,?)",
            (lesson.project_id, lesson.task_id, lesson.content.strip(), now),
        )
        return {"id": cur.lastrowid}


@router.get("/lessons/search")
def search_lessons(
    project_id: int,
    q: str,
    limit: int = 5,
) -> list[dict]:
    """Return top-N lessons for *project_id* ranked by FTS5 relevance to *q*."""
    if not q.strip():
        return []
    # Escape FTS5 query: wrap in double-quotes to treat as phrase, strip quotes from input
    safe_q = q.replace('"', " ").strip()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT l.id, l.project_id, l.task_id, l.content, l.created_at,
                   rank AS score
            FROM lessons_fts
            JOIN lessons l ON lessons_fts.rowid = l.id
            WHERE lessons_fts MATCH ? AND l.project_id = ?
            ORDER BY rank
            LIMIT ?
            """,
            (safe_q, project_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/lessons")
def list_lessons(
    project_id: int,
    task_id: Optional[int] = None,
    limit: int = 50,
) -> list[dict]:
    q = "SELECT * FROM lessons WHERE project_id=?"
    args: list = [project_id]
    if task_id is not None:
        q += " AND task_id=?"
        args.append(task_id)
    q += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]
