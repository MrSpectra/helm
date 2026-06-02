"""Ingest orchestration: text → project (auto-create if needed) → task rows."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from fastapi import HTTPException

from helm_core import settings_store
from helm_core.db import db
from helm_core.events import log_event
from helm_core.services.ingest_parser import (
    auto_name_from_text,
    guess_priority,
    make_title,
    norm_title,
    slugify,
    split_text_to_tasks,
)
from helm_core.services.self_project import (
    build_verify_task,
    ensure_self_project,
    is_verify_task_title,
    looks_like_helm_task,
)


def _ensure_project(
    project_id: Optional[int], project_name: Optional[str], text: str
) -> tuple[int, bool, str]:
    """Return (pid, auto_created, name). No long transactions held."""
    if project_id is not None:
        with db() as conn:
            r = conn.execute(
                "SELECT name FROM projects WHERE id=?", (project_id,)
            ).fetchone()
            if not r:
                raise HTTPException(404, "project not found")
            return project_id, False, r["name"]

    name = (project_name or "").strip() or auto_name_from_text(text)
    # Ленивый импорт - projects.py тоже импортирует services, избегаем цикла.
    from helm_core.routes.projects import projects_base_dir

    with db() as conn:
        base, i = name, 1
        while conn.execute(
            "SELECT 1 FROM projects WHERE name=?", (name,)
        ).fetchone():
            i += 1
            name = f"{base} ({i})"
        auto_path = projects_base_dir() / slugify(name)
        try:
            auto_path.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        cur = conn.execute(
            "INSERT INTO projects(name, path, repo_url, vision, created_at) "
            "VALUES (?,?,?,?,?)",
            (name, str(auto_path), None, "", time.time()),
        )
        pid = cur.lastrowid
    return pid, True, name


def _insert_tasks_sync(
    pid: int, chunks: list, default_priority: int, default_mode: str
) -> list[dict]:
    """Sync insert path. chunks may be list[str] (legacy) or list[dict] (new parser)."""
    created: list[dict] = []
    with db() as conn:
        existing = {
            norm_title(r["title"])
            for r in conn.execute(
                "SELECT title FROM tasks WHERE project_id=?", (pid,)
            ).fetchall()
        }
        max_order = conn.execute(
            "SELECT COALESCE(MAX(queue_order),0) AS m FROM tasks WHERE project_id=?",
            (pid,),
        ).fetchone()["m"]
        for i, chunk in enumerate(chunks):
            if isinstance(chunk, dict):
                title = chunk.get("title") or ""
                desc = chunk.get("desc") or ""
                prio = chunk.get("prio") or default_priority
                skill_hint = chunk.get("skill_hint") or "implement"
            else:
                title = make_title(chunk)
                desc = chunk if len(chunk) > len(title) else ""
                prio = guess_priority(chunk, default_priority)
                skill_hint = "implement"
            if not title or norm_title(title) in existing:
                continue
            cur = conn.execute(
                """INSERT INTO tasks(
                       project_id,title,description,priority,mode,acceptance,
                       skill_hint,queue_order,created_at
                   ) VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    pid,
                    title,
                    desc,
                    prio,
                    default_mode,
                    "",
                    skill_hint,
                    max_order + (i + 1) * 10,
                    time.time(),
                ),
            )
            created.append({"id": cur.lastrowid, "title": title, "priority": prio})
            existing.add(norm_title(title))
        # re-sort queue_order by priority
        rows = conn.execute(
            "SELECT id FROM tasks WHERE project_id=? AND status IN ('backlog','queued') "
            "ORDER BY priority ASC, queue_order ASC, id ASC",
            (pid,),
        ).fetchall()
        for idx, r in enumerate(rows):
            conn.execute(
                "UPDATE tasks SET queue_order=? WHERE id=?", ((idx + 1) * 10, r["id"])
            )
    return created


async def do_ingest(
    project_id: Optional[int],
    project_name: Optional[str],
    text: str,
    default_priority: int = 3,
    default_mode: str = "hybrid",
    smart_split: bool = False,
) -> dict:
    chunks: list
    smart_used = False
    smart_project_name: Optional[str] = None
    if smart_split:
        try:
            from helm_core.services.smart_ingest import smart_decompose

            smart = await smart_decompose(text)
        except Exception:
            smart = None
        if smart and smart.get("tasks"):
            chunks = [
                {
                    "title": t.get("title"),
                    "desc": t.get("desc", ""),
                    "prio": t.get("prio", default_priority),
                }
                for t in smart["tasks"]
            ]
            smart_used = True
            smart_project_name = smart.get("project_name")
            # Prefer Claude-suggested name only when the user didn't pick an
            # existing project and didn't supply a name.
            if project_id is None and not project_name and smart_project_name:
                project_name = smart_project_name
        else:
            chunks = split_text_to_tasks(text)
    else:
        chunks = split_text_to_tasks(text)

    if not chunks:
        raise HTTPException(400, "пустой текст")

    # ── Auto-route Helm-self tasks ────────────────────────────────────────
    # Если пользователь не указал проект явно и текст явно про сам Helm -
    # кладём задачи в специальный self-проект, путь которого указывает на
    # исходники работающего сервера. Это чинит проблему "Helm сделал 13 задач
    # в пустой папке, а живой код не поменялся".
    auto_routed_to_self = False
    self_matched_keywords: list[str] = []
    if (
        project_id is None
        and not project_name
        and settings_store.get("ingest_auto_detect_self")
    ):
        is_helm, matches = looks_like_helm_task(text)
        if is_helm:
            pid, self_created, pname = ensure_self_project()
            if self_created:
                await log_event(
                    pid, None, "project.created",
                    {"name": pname, "auto": True, "reason": "helm-self-detected"},
                )
            auto_routed_to_self = True
            self_matched_keywords = matches[:8]  # cap log payload
            await log_event(
                pid, None, "ingest.auto_routed_to_self",
                {"matches": self_matched_keywords},
            )
            auto_created = False  # project exists now either way
        else:
            pid, auto_created, pname = _ensure_project(project_id, project_name, text)
            if auto_created:
                await log_event(
                    pid, None, "project.created", {"name": pname, "auto": True}
                )
    else:
        pid, auto_created, pname = _ensure_project(project_id, project_name, text)
        if auto_created:
            await log_event(pid, None, "project.created", {"name": pname, "auto": True})

    # ── Auto-append final verify/sync task ─────────────────────────────────
    # После серии импортированных задач добавляем одну финальную: убедиться что
    # ничего не сломано, синхронизировать папки-близнецы, короткий отчёт.
    # Не дублируем: если среди импортированных чанков уже есть "Финалка:" -
    # не добавляем вторую; также проверяем активные задачи в проекте.
    verify_added = False
    add_verify = bool(settings_store.get("ingest_add_verify_task"))
    if add_verify:
        has_verify_in_chunks = any(
            isinstance(c, dict) and is_verify_task_title(c.get("title") or "")
            for c in chunks
        )
        if not has_verify_in_chunks:
            with db() as conn:
                has_verify_pending = conn.execute(
                    "SELECT 1 FROM tasks WHERE project_id=? AND status IN "
                    "('backlog','queued','in_progress') AND title LIKE 'Финалка:%' "
                    "LIMIT 1",
                    (pid,),
                ).fetchone()
            if not has_verify_pending:
                verify_chunk = build_verify_task(
                    priority=max(default_priority, 2),
                    mode=default_mode,
                )
                chunks = chunks + [verify_chunk]
                verify_added = True

    created = _insert_tasks_sync(pid, chunks, default_priority, default_mode)
    await log_event(
        pid, None, "tasks.ingested",
        {
            "count": len(created),
            "smart": smart_used,
            "auto_routed_to_self": auto_routed_to_self,
            "verify_added": verify_added,
        },
    )

    return {
        "created": created,
        "total": len(created),
        "skipped": len(chunks) - len(created),
        "project_id": pid,
        "project_name": pname,
        "auto_created_project": auto_created,
        "smart_used": smart_used,
        "smart_project_name": smart_project_name,
        "auto_routed_to_self": auto_routed_to_self,
        "self_matched_keywords": self_matched_keywords,
        "verify_added": verify_added,
    }
