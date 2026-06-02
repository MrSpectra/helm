"""/sessions/start, /sessions/{sid}/close, /sessions/{sid}/auto-summary, GET /sessions."""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
import urllib.request
from typing import Any, Optional

logger = logging.getLogger(__name__)

# Статичный системный промпт для генерации саммари сессий.
# cache_control выставлен для Anthropic API (ephemeral, TTL=5 мин).
# Haiku требует >4096 токенов для кэширования; при текущем размере промпта
# кэш не активируется - каждый вызов платит полную цену токенов.
_AUTO_SUMMARY_SYSTEM_PROMPT = """\
Ты - ИИ-ассистент Helm, оркестратора Claude Code-агентов. Агенты берут задачи \
из SQLite-очереди, выполняют в изолированных git worktree и фиксируют результат коммитами.

Статусы задач: done (закоммичено) | failed (без результата) | in_progress | pending.

Типы активностей: commit (главный - содержит сообщение коммита) | plan | attempt \
| test (N passed/failed) | error | artifact | checkpoint | review | rate_limit.

Составь дайджест сессии (3-5 предложений, русский деловой стиль):
1. Итог: сколько задач done/failed/в работе.
2. Ключевые результаты: что сделано со ссылкой на коммиты.
3. Проблемы: что провалилось и почему (если были).

Включай: названия задач, описания коммитов, ошибки, результаты тестов.
Не включай: технические шаги агента, timestamp-ы, субъективные оценки.

Нет задач → «Сессия без задач». Мало данных → 1-2 предложения.
"""

from fastapi import APIRouter, HTTPException

from helm_core import settings_store
from helm_core.db import db
from helm_core.events import log_event
from helm_core.models import SessionClose, SessionIn
from helm_core.services.tg_alert import send_tg_alert
from helm_core.services.tg_review import build_review_report, send_review_report

router = APIRouter(tags=["sessions"])


@router.post("/sessions/start")
async def start_session(s: SessionIn) -> dict:
    with db() as conn:
        active = conn.execute(
            "SELECT id, started_at FROM sessions WHERE project_id=? AND ended_at IS NULL",
            (s.project_id,),
        ).fetchone()
        if active:
            raise HTTPException(
                409,
                {"detail": "active session exists", "session_id": active["id"],
                 "started_at": active["started_at"]},
            )
        cur = conn.execute(
            "INSERT INTO sessions(project_id, started_at) VALUES (?,?)",
            (s.project_id, time.time()),
        )
    await log_event(s.project_id, None, "session.started", {})
    return {"id": cur.lastrowid}


@router.get("/sessions/active")
def get_active_session(project_id: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM sessions WHERE project_id=? AND ended_at IS NULL "
            "ORDER BY started_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
    return {"session": dict(r) if r else None}


@router.post("/sessions/{sid}/close")
async def close_session(sid: int, body: SessionClose) -> dict:
    with db() as conn:
        conn.execute(
            "UPDATE sessions SET ended_at=?, tasks_done=?, tasks_failed=?, summary=? "
            "WHERE id=?",
            (time.time(), body.tasks_done, body.tasks_failed, body.summary, sid),
        )
        r = conn.execute(
            "SELECT project_id FROM sessions WHERE id=?", (sid,)
        ).fetchone()
    if r:
        await log_event(
            r["project_id"],
            None,
            "session.closed",
            {"done": body.tasks_done, "failed": body.tasks_failed},
        )
        with db() as conn2:
            proj = conn2.execute(
                "SELECT name FROM projects WHERE id=?", (r["project_id"],)
            ).fetchone()
        proj_name = proj["name"] if proj else f"project #{r['project_id']}"

        if body.tasks_failed > 0:
            await asyncio.to_thread(
                send_tg_alert,
                f"⚠️ <b>Helm</b>: сессия закрыта с {body.tasks_failed} ошибками\n"
                f"Проект: {proj_name}\n"
                f"Выполнено: {body.tasks_done}, Упало: {body.tasks_failed}",
            )

        # Always send structured report to the review chat (if configured).
        review_msg = build_review_report(
            session_id=sid,
            project_name=proj_name,
            tasks_done=body.tasks_done,
            tasks_failed=body.tasks_failed,
            summary=body.summary,
        )
        await asyncio.to_thread(send_review_report, review_msg, r["project_id"])
    return {"ok": True}


@router.post("/sessions/{sid}/auto-summary")
async def session_auto_summary(sid: int) -> dict:
    """Generate session summary from activity steps.

    Uses the Claude API when an ``anthropic_key`` setting is configured,
    otherwise falls back to a cheap statistical summary.
    """
    anthropic_key = str(settings_store.get("anthropic_key") or "")
    with db() as conn:
        sess = conn.execute(
            "SELECT * FROM sessions WHERE id=?", (sid,)
        ).fetchone()
        if not sess:
            raise HTTPException(404, "session not found")
        task_rows = conn.execute(
            "SELECT id, title, status FROM tasks "
            "WHERE project_id=? AND started_at>=? "
            "AND (completed_at<=? OR status='in_progress')",
            (
                sess["project_id"],
                sess["started_at"],
                sess["ended_at"] or time.time(),
            ),
        ).fetchall()
        task_ids = [r["id"] for r in task_rows]
        activity_rows: list[sqlite3.Row] = []
        if task_ids:
            placeholders = ",".join("?" * len(task_ids))
            activity_rows = conn.execute(
                f"SELECT kind, summary FROM activity "
                f"WHERE task_id IN ({placeholders}) "
                f"ORDER BY timestamp ASC LIMIT 200",
                task_ids,
            ).fetchall()

    if not anthropic_key:
        from collections import Counter

        kinds = Counter(r["kind"] for r in activity_rows)
        done = sum(1 for t in task_rows if t["status"] == "done")
        failed = sum(1 for t in task_rows if t["status"] == "failed")
        lines = [f"Задач: {len(task_rows)} (done: {done}, failed: {failed})."]
        if kinds:
            lines.append(
                "Шаги: " + ", ".join(f"{k}×{v}" for k, v in kinds.most_common())
            )
        if activity_rows:
            commits = [
                r["summary"] for r in activity_rows if r["kind"] == "commit"
            ][-5:]
            if commits:
                lines.append("Коммиты: " + "; ".join(commits))
        summary = " ".join(lines)
    else:
        task_list = "\n".join(
            f"- [{t['status']}] #{t['id']}: {t['title']}" for t in task_rows
        )
        steps_text = "\n".join(
            f"{r['kind']}: {r['summary']}" for r in activity_rows
        )
        user_message = (
            f"Задачи сессии:\n{task_list or '-'}\n\n"
            f"Журнал активности агента ({len(activity_rows)} записей):\n"
            f"{steps_text or '-'}"
        )
        try:
            payload = json.dumps(
                {
                    "model": "claude-haiku-4-5-20251001",
                    "max_tokens": 512,
                    "system": [
                        {
                            "type": "text",
                            "text": _AUTO_SUMMARY_SYSTEM_PROMPT,
                            # cache_control кэширует статичный системный промпт между
                            # повторными вызовами (ephemeral TTL = 5 минут).
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    "messages": [{"role": "user", "content": user_message}],
                }
            ).encode()
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=payload,
                headers={
                    "x-api-key": anthropic_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read())
            summary = result["content"][0]["text"].strip()
            usage = result.get("usage", {})
            cache_read = usage.get("cache_read_input_tokens", 0)
            cache_created = usage.get("cache_creation_input_tokens", 0)
            logger.info(
                "auto-summary session=%d input=%d cache_created=%d cache_read=%d",
                sid,
                usage.get("input_tokens", 0),
                cache_created,
                cache_read,
            )
            if cache_read > 0:
                logger.info(
                    "auto-summary cache HIT session=%d read=%d tokens",
                    sid,
                    cache_read,
                )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"Claude API error: {exc}")

    with db() as conn:
        conn.execute(
            "UPDATE sessions SET summary=? WHERE id=?", (summary, sid)
        )
    return {"id": sid, "summary": summary}


@router.get("/sessions")
def list_sessions(project_id: Optional[int] = None, limit: int = 30) -> list[dict]:
    q = "SELECT * FROM sessions WHERE 1=1"
    args: list[Any] = []
    if project_id is not None:
        q += " AND project_id=?"
        args.append(project_id)
    q += " ORDER BY started_at DESC LIMIT ?"
    args.append(limit)
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]
