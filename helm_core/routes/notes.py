"""/notes CRUD + quick-note (creates note in Заметки project and sends to TG)."""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, HTTPException

from helm_core.db import db
from helm_core.events import log_event
from helm_core.models import NoteIn, NoteUpdate, QuickNoteIn
from helm_core.services.tg_alert import send_tg_alert

_NOTES_PROJECT_NAME = "📝 Заметки"

router = APIRouter(tags=["notes"])


@router.get("/notes")
def list_notes(
    project_id: Optional[int] = None,
    task_id: Optional[int] = None,
    limit: int = 200,
) -> list[dict]:
    q = "SELECT * FROM notes WHERE 1=1"
    args: list[Any] = []
    if project_id is not None:
        q += " AND project_id=?"
        args.append(project_id)
    if task_id is not None:
        q += " AND task_id=?"
        args.append(task_id)
    q += " ORDER BY updated_at DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]


@router.post("/notes")
async def create_note(n: NoteIn) -> dict:
    now = time.time()
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO notes(project_id,task_id,title,body,kind,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (n.project_id, n.task_id, n.title, n.body, n.kind, now, now),
        )
        nid = cur.lastrowid
    await log_event(
        n.project_id,
        n.task_id,
        "note.created",
        {"id": nid, "title": n.title[:60], "kind": n.kind},
    )
    return {"id": nid}


@router.get("/notes/{nid}")
def get_note(nid: int) -> dict:
    with db() as conn:
        r = conn.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
        if not r:
            raise HTTPException(404, "not found")
        return dict(r)


@router.patch("/notes/{nid}")
async def update_note(nid: int, u: NoteUpdate) -> dict:
    fields = {k: v for k, v in u.model_dump().items() if v is not None}
    if not fields:
        return {"ok": True}
    fields["updated_at"] = time.time()
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE notes SET {sets} WHERE id=?", (*fields.values(), nid))
        r = conn.execute("SELECT project_id FROM notes WHERE id=?", (nid,)).fetchone()
    if r:
        await log_event(r["project_id"], None, "note.updated", {"id": nid})
    return {"ok": True}


@router.delete("/notes/{nid}")
async def delete_note(nid: int) -> dict:
    with db() as conn:
        r = conn.execute("SELECT project_id FROM notes WHERE id=?", (nid,)).fetchone()
        conn.execute("DELETE FROM notes WHERE id=?", (nid,))
    if r:
        await log_event(r["project_id"], None, "note.deleted", {"id": nid})
    return {"ok": True}


from helm_core.config import BOT_DB_PATH as _BOT_DB_PATH  # override via HELM_BOT_DB


def _sync_note_to_bot_db(title: str, body: str) -> None:
    """Write the note into the bot's own SQLite so it appears in /notes."""
    import sqlite3 as _sqlite3
    try:
        conn = _sqlite3.connect(_BOT_DB_PATH, timeout=3)
        conn.execute(
            "INSERT INTO notes(title, text) VALUES (?, ?)",
            (title, body),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass  # bot DB sync is best-effort — never break the main flow


@router.post("/notes/quick")
async def quick_note(data: QuickNoteIn) -> dict:
    """Create a note in the '📝 Заметки' project and fire a Telegram message."""
    title = data.title.strip()
    body = data.body.strip()
    if not body:
        raise HTTPException(400, "body is required")

    now = time.time()

    with db() as conn:
        # Find or create the Заметки project
        proj = conn.execute(
            "SELECT id FROM projects WHERE name=?", (_NOTES_PROJECT_NAME,)
        ).fetchone()
        if proj:
            project_id: int = proj["id"]
        else:
            cur = conn.execute(
                "INSERT INTO projects(name, path, vision, created_at) VALUES (?,?,?,?)",
                (_NOTES_PROJECT_NAME, "__notes__", "Быстрые заметки из Helm", now),
            )
            project_id = cur.lastrowid

        # Default title from body if empty.
        if not title:
            title = body.splitlines()[0][:80] if body else datetime.now().strftime("%Y-%m-%d %H:%M")

        cur2 = conn.execute(
            "INSERT INTO notes(project_id,task_id,title,body,kind,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (project_id, None, title, body, "quick", now, now),
        )
        note_id = cur2.lastrowid

    # Best-effort sync to the Telegram bot's own DB so /notes command sees it.
    _sync_note_to_bot_db(title, body)

    # Fire-and-forget Telegram alert — errors are swallowed inside.
    try:
        send_tg_alert(f"📝 {title}\n\n{body}")
    except Exception:
        pass

    await log_event(
        project_id,
        None,
        "note.created",
        {"id": note_id, "title": title[:60], "kind": "quick"},
    )
    return {"id": note_id, "project_id": project_id, "title": title}
