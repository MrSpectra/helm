"""/feed — единая лента «что вообще происходит в Helm».

Объединяет три источника в один хронологический поток:

  * ``events`` — все системные события (task.started/finished, project.created,
    project.review_requested, pool.started, ingest.auto_routed_to_self, …).
  * ``tasks`` (status in done/failed) — с приклеенным ``summary`` и
    ``changed_files``, чтобы на фронте сразу было видно «что именно сделано».
  * ``commits`` — записи из таблицы commits.

Каждая запись нормализуется в одинаковую форму:

    {
        "id":          str,        # "event:123" | "task:45" | "commit:9"
        "kind":        str,         # "task.done" | "task.failed" | "event" | "commit"
        "ts":          float,       # epoch seconds
        "project_id":  int | None,
        "project_name": str | None,
        "task_id":     int | None,
        "task_title":  str | None,
        "title":       str,         # заголовок карточки в UI
        "subtitle":    str,         # строка-подзаголовок (обычно тип события)
        "summary":     str,         # markdown-тело для task.done/failed (иначе '')
        "meta":        dict,        # type-specific (commit sha, merge_status, etc.)
    }

Сортировка — по ts DESC. Клиент сам делает пагинацию через ``since``/``limit``.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter

from helm_core.db import db

router = APIRouter(tags=["feed"])


# ── Type filter helpers ───────────────────────────────────────────────────
# Пользователь может прислать types="task,commit,event" или отдельно:
# "task.done,task.failed" чтобы отфильтровать.
_KIND_ALIASES = {
    "tasks": {"task.done", "task.failed"},
    "task": {"task.done", "task.failed"},
    "events": {"event"},
    "event": {"event"},
    "commits": {"commit"},
    "commit": {"commit"},
}


def _parse_types(raw: Optional[str]) -> Optional[set[str]]:
    if not raw:
        return None
    want: set[str] = set()
    for part in raw.split(","):
        p = part.strip().lower()
        if not p:
            continue
        if p in _KIND_ALIASES:
            want |= _KIND_ALIASES[p]
        else:
            want.add(p)
    return want or None


# ── Individual source loaders ────────────────────────────────────────────
def _load_tasks(
    project_id: Optional[int], since: Optional[float], limit: int
) -> list[dict]:
    """Вернуть завершённые задачи (done/failed) с summary, отсортированные по completed_at DESC."""
    q = (
        "SELECT t.id, t.title, t.project_id, t.status, t.completed_at, "
        "       t.summary, t.changed_files, t.commit_sha, t.commit_msg, "
        "       t.merge_status, t.error, p.name AS project_name "
        "  FROM tasks t LEFT JOIN projects p ON p.id=t.project_id "
        " WHERE t.status IN ('done','failed') AND t.completed_at IS NOT NULL"
    )
    args: list[Any] = []
    if project_id is not None:
        q += " AND t.project_id=?"
        args.append(project_id)
    if since is not None:
        q += " AND t.completed_at > ?"
        args.append(since)
    q += " ORDER BY t.completed_at DESC LIMIT ?"
    args.append(limit)

    out: list[dict] = []
    with db() as conn:
        for r in conn.execute(q, args).fetchall():
            changed: list[str] = []
            if r["changed_files"]:
                try:
                    changed = json.loads(r["changed_files"]) or []
                except Exception:
                    changed = []
            out.append(
                {
                    "id": f"task:{r['id']}",
                    "kind": f"task.{r['status']}",
                    "ts": float(r["completed_at"]),
                    "project_id": r["project_id"],
                    "project_name": r["project_name"],
                    "task_id": r["id"],
                    "task_title": r["title"],
                    "title": r["title"],
                    "subtitle": (
                        "✓ выполнено" if r["status"] == "done"
                        else f"✗ {r['error'] or 'fail'}"
                    ),
                    "summary": r["summary"] or "",
                    "meta": {
                        "status": r["status"],
                        "merge_status": r["merge_status"],
                        "commit_sha": r["commit_sha"] or "",
                        "commit_msg": r["commit_msg"] or "",
                        "files": changed[:20],
                        "files_total": len(changed),
                    },
                }
            )
    return out


def _load_events(
    project_id: Optional[int], since: Optional[float], limit: int
) -> list[dict]:
    """Вернуть записи из events с нормализованным заголовком."""
    q = (
        "SELECT e.id, e.timestamp, e.project_id, e.task_id, e.type, e.payload, "
        "       p.name AS project_name, t.title AS task_title "
        "  FROM events e LEFT JOIN projects p ON p.id=e.project_id "
        "                LEFT JOIN tasks    t ON t.id=e.task_id "
        " WHERE 1=1"
    )
    args: list[Any] = []
    if project_id is not None:
        q += " AND e.project_id=?"
        args.append(project_id)
    if since is not None:
        q += " AND e.timestamp > ?"
        args.append(since)
    # Отфильтруем шумные task.finished — они дублируют task-карточки с саммари.
    q += " AND e.type NOT IN ('task.finished','task.started','task.summary_failed')"
    q += " ORDER BY e.timestamp DESC LIMIT ?"
    args.append(limit)

    out: list[dict] = []
    with db() as conn:
        for r in conn.execute(q, args).fetchall():
            try:
                payload = json.loads(r["payload"] or "{}")
            except Exception:
                payload = {}
            out.append(
                {
                    "id": f"event:{r['id']}",
                    "kind": "event",
                    "ts": float(r["timestamp"]),
                    "project_id": r["project_id"],
                    "project_name": r["project_name"],
                    "task_id": r["task_id"],
                    "task_title": r["task_title"],
                    "title": _humanise_event(r["type"], payload),
                    "subtitle": r["type"],
                    "summary": "",
                    "meta": {"type": r["type"], "payload": payload},
                }
            )
    return out


def _load_commits(
    project_id: Optional[int], since: Optional[float], limit: int
) -> list[dict]:
    q = (
        "SELECT c.*, p.name AS project_name, t.title AS task_title "
        "  FROM commits c LEFT JOIN projects p ON p.id=c.project_id "
        "                 LEFT JOIN tasks    t ON t.id=c.task_id "
        " WHERE 1=1"
    )
    args: list[Any] = []
    if project_id is not None:
        q += " AND c.project_id=?"
        args.append(project_id)
    if since is not None:
        q += " AND c.timestamp > ?"
        args.append(since)
    q += " ORDER BY c.timestamp DESC LIMIT ?"
    args.append(limit)

    out: list[dict] = []
    with db() as conn:
        for r in conn.execute(q, args).fetchall():
            out.append(
                {
                    "id": f"commit:{r['id']}",
                    "kind": "commit",
                    "ts": float(r["timestamp"]),
                    "project_id": r["project_id"],
                    "project_name": r["project_name"],
                    "task_id": r["task_id"],
                    "task_title": r["task_title"],
                    "title": (r["message"] or "").splitlines()[0][:200],
                    "subtitle": f"commit {r['sha'][:10]}",
                    "summary": "",
                    "meta": {
                        "sha": r["sha"],
                        "files": r["files"] or 0,
                        "insertions": r["insertions"] or 0,
                        "deletions": r["deletions"] or 0,
                    },
                }
            )
    return out


# ── Event type → человеко-читаемый заголовок ─────────────────────────────
def _humanise_event(etype: str, payload: dict) -> str:
    """Превратить 'project.created' + payload в '+ проект «X» создан'."""
    name = payload.get("name") or ""
    reason = payload.get("reason") or ""

    mapping = {
        "project.created": f"+ проект создан: {name}" + (" (auto)" if payload.get("auto") else ""),
        "project.updated": f"⚙ проект обновлён: {name}",
        "project.archived": f"⎯ проект в архив: {name}",
        "project.restored": f"↺ проект восстановлен: {name}",
        "project.review_requested": (
            f"⏸ ревью: {payload.get('tasks_since_last_review','?')} задач сделано, "
            f"пауза на осмотр"
        ),
        "ingest.auto_routed_to_self": (
            "⚡ импорт ушёл в Helm-self ("
            + ", ".join((payload.get("matches") or [])[:3])
            + ")"
        ),
        "tasks.ingested": (
            f"↑ импортировано задач: {payload.get('count','?')}"
            + (" (+финалка)" if payload.get("verify_added") else "")
        ),
        "pool.started": f"▶ pool запущен ({payload.get('n','?')} воркеров)",
        "pool.stopped": "■ pool остановлен",
        "worker.started": f"• worker #{payload.get('id','?')} онлайн",
        "worker.stopped": f"• worker #{payload.get('id','?')} выключен",
        "control.pause": "⏸ пауза" + (f": {reason}" if reason else ""),
        "control.resume": "▶ возобновлено",
        "control.stop_after_current": "◼ стоп после текущей",
        "directive.created": f"↳ директива: {payload.get('text','')[:120]}",
        "rate_limit.hit": "⚠ rate-limit от Claude",
        "rate_limit.cleared": "✓ rate-limit снят",
    }
    if etype in mapping:
        return mapping[etype]
    # fallback: показать тип + name если есть
    return f"{etype}" + (f" — {name}" if name else "")


# ── Endpoint ──────────────────────────────────────────────────────────────
@router.get("/feed")
def get_feed(
    since: Optional[float] = None,
    limit: int = 50,
    project_id: Optional[int] = None,
    types: Optional[str] = None,
) -> dict:
    """Единая лента активности (task-саммари + commits + events).

    Параметры:
      * ``since`` — вернуть записи с ``ts > since`` (для поллинга).
      * ``limit`` — общий лимит (применяется после слияния). По умолчанию 50.
      * ``project_id`` — ограничить одним проектом.
      * ``types`` — CSV из {``task``, ``event``, ``commit``} или конкретных
        ``task.done`` / ``task.failed``. По умолчанию — всё.
    """
    limit = max(1, min(500, limit))
    per_src = max(20, min(limit * 2, 300))

    want = _parse_types(types)

    items: list[dict] = []
    if want is None or {"task.done", "task.failed"} & want:
        items.extend(_load_tasks(project_id, since, per_src))
    if want is None or "event" in want:
        items.extend(_load_events(project_id, since, per_src))
    if want is None or "commit" in want:
        items.extend(_load_commits(project_id, since, per_src))

    # Финальный фильтр по kind (если пользователь хотел только task.done).
    if want:
        items = [it for it in items if it["kind"] in want]

    items.sort(key=lambda x: x["ts"], reverse=True)
    items = items[:limit]
    return {
        "items": items,
        "total": len(items),
        "newest_ts": items[0]["ts"] if items else None,
        "oldest_ts": items[-1]["ts"] if items else None,
    }
