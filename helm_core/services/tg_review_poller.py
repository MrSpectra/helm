"""Background long-poll listener for the Telegram review chat.

Watches the review chat (tg_review_chat setting) and maps incoming messages
to helm-core actions:

    /task <description>               - create a task in the project of the replied-to report
    /review_task <pid> <description>  - create a task in a project (explicit pid)
    /review_start [pid]               - resume work (global or per-project)
    /review_pause [pid]               - pause work (global or per-project)
    /review_redo [pid]                - re-queue all failed tasks
    any other text                    - create a global directive (priority=steer)

No-op if tg_token or tg_review_chat are not configured.
Skips messages that arrived before the process started (survives restarts
without replaying old messages).
"""
from __future__ import annotations

import asyncio
import json
import time
import urllib.request
from typing import Optional

from helm_core import control, directives, settings_store
from helm_core.db import db
from helm_core.events import log_event
from helm_core.services.tg_review import get_project_for_message

# Ignore messages older than this timestamp (set at module import = startup time).
_BOOT_TIME = time.time()


# ── Telegram helpers ──────────────────────────────────────────────────────────

def _tg_call(token: str, method: str, payload: dict) -> Optional[dict]:
    """Make a synchronous Telegram Bot API call. Returns parsed JSON or None."""
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(payload).encode("utf-8")
    try:
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            return json.loads(resp.read())
    except Exception:
        return None


async def _reply(token: str, chat_id: str, text: str) -> None:
    """Send a reply to the review chat (best-effort, swallows errors)."""
    await asyncio.to_thread(_tg_call, token, "sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    })


# ── DB helpers ────────────────────────────────────────────────────────────────

def _get_project(pid: int) -> Optional[dict]:
    with db() as conn:
        r = conn.execute(
            "SELECT id, name FROM projects WHERE id=? AND deleted_at IS NULL",
            (pid,),
        ).fetchone()
    return dict(r) if r else None


# ── Intent handlers ───────────────────────────────────────────────────────────

async def _handle_create_task(
    token: str,
    chat_id: str,
    parts: list[str],
    reply_pid: Optional[int] = None,
) -> None:
    """/task <title> (reply to report)  OR  /review_task <pid> <title>

    Creates the task in the DB and fires task.created event (same as POST /tasks).
    """
    cmd = parts[0].lower().split("@")[0]

    if cmd == "/task":
        if reply_pid is None:
            await _reply(
                token, chat_id,
                "Ответьте на отчёт проекта чтобы использовать <code>/task</code>,\n"
                "или укажите явно: <code>/review_task {pid} {описание}</code>",
            )
            return
        if len(parts) < 2:
            await _reply(token, chat_id,
                         "Формат: <code>/task {описание задачи}</code>")
            return
        pid = reply_pid
        title = " ".join(parts[1:]).strip()
    else:  # /review_task
        if len(parts) < 3:
            await _reply(token, chat_id,
                         "Формат: <code>/review_task {pid} {описание задачи}</code>")
            return
        try:
            pid = int(parts[1])
        except ValueError:
            await _reply(token, chat_id, "pid должен быть числом")
            return
        title = parts[2].strip()

    proj = _get_project(pid)
    if not proj:
        await _reply(token, chat_id, f"Проект #{pid} не найден")
        return

    with db() as conn:
        max_order = conn.execute(
            "SELECT COALESCE(MAX(queue_order), 0) AS m FROM tasks WHERE project_id=?",
            (pid,),
        ).fetchone()["m"]
        cur = conn.execute(
            "INSERT INTO tasks"
            "(project_id, title, description, priority, mode, acceptance,"
            " depends_on, queue_order, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (pid, title, title, 3, "hybrid", "", "", max_order + 10, time.time()),
        )
        tid = cur.lastrowid

    await log_event(pid, tid, "task.created", {
        "title": title, "priority": 3, "source": "tg_review",
    })
    await _reply(
        token, chat_id,
        f"Задача #{tid} создана в проекте <b>{proj['name']}</b>:\n"
        f"<i>{title[:200]}</i>",
    )


async def _handle_start(token: str, chat_id: str, parts: list[str]) -> None:
    """/review_start [pid]"""
    pid = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    control.resume(pid)
    scope = f"проект #{pid}" if pid else "глобально"
    await _reply(token, chat_id, f"Работа возобновлена ({scope})")


async def _handle_pause(token: str, chat_id: str, parts: list[str]) -> None:
    """/review_pause [pid]"""
    pid = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    control.pause(pid, reason="Пауза из Telegram review-чата")
    scope = f"проект #{pid}" if pid else "глобально"
    await _reply(token, chat_id, f"Работа приостановлена ({scope})")


async def _handle_redo(token: str, chat_id: str, parts: list[str]) -> None:
    """/review_redo [pid] - re-queue failed tasks."""
    if len(parts) > 1 and parts[1].isdigit():
        pid = int(parts[1])
        with db() as conn:
            cur = conn.execute(
                "UPDATE tasks SET status='queued', error=NULL"
                " WHERE project_id=? AND status='failed'",
                (pid,),
            )
            count = cur.rowcount
        proj = _get_project(pid)
        name = proj["name"] if proj else f"#{pid}"
        await _reply(token, chat_id,
                     f"Поставлено в очередь {count} упавших задач "
                     f"в проекте <b>{name}</b>")
    else:
        with db() as conn:
            cur = conn.execute(
                "UPDATE tasks SET status='queued', error=NULL"
                " WHERE status='failed'"
            )
            count = cur.rowcount
        await _reply(token, chat_id,
                     f"Поставлено в очередь {count} упавших задач (все проекты)")


async def _handle_directive(token: str, chat_id: str, text: str) -> None:
    """Any free-form text → global directive."""
    d = directives.create(text=text, project_id=None, priority="steer")
    await _reply(token, chat_id,
                 f"Директива #{d['id']} принята:\n<i>{text[:200]}</i>")


# ── Main dispatcher ───────────────────────────────────────────────────────────

async def _dispatch(
    token: str,
    chat_id: str,
    text: str,
    reply_pid: Optional[int] = None,
) -> None:
    """Parse one message and run the matching handler."""
    text = text.strip()
    if not text:
        return

    parts = text.split(None, 2)
    cmd = parts[0].lower().split("@")[0]  # strip @BotName suffix if present

    if cmd in ("/task", "/review_task"):
        await _handle_create_task(token, chat_id, parts, reply_pid)
    elif cmd == "/review_start":
        await _handle_start(token, chat_id, parts)
    elif cmd == "/review_pause":
        await _handle_pause(token, chat_id, parts)
    elif cmd == "/review_redo":
        await _handle_redo(token, chat_id, parts)
    else:
        # Catch-all: any text becomes a global directive
        await _handle_directive(token, chat_id, text)


# ── Polling loop ──────────────────────────────────────────────────────────────

async def review_chat_poller() -> None:
    """Async background task: long-poll Telegram for review chat messages.

    Lifecycle:
    - Silently skips iterations when tg_token / tg_review_chat not set.
    - Skips messages older than process start (avoids replaying on restart).
    - On any error: logs to stdout, sleeps 10 s, retries.
    - Stops cleanly on asyncio.CancelledError.
    """
    offset = 0

    while True:
        try:
            token = str(settings_store.get("tg_token") or "").strip()
            chat_id = str(settings_store.get("tg_review_chat") or "").strip()

            if not token or not chat_id:
                await asyncio.sleep(30)
                continue

            result = await asyncio.to_thread(
                _tg_call, token, "getUpdates",
                {"timeout": 20, "offset": offset, "allowed_updates": ["message"]},
            )

            if not result or not result.get("ok"):
                await asyncio.sleep(5)
                continue

            updates = result.get("result", [])
            for upd in updates:
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}

                # Only process messages from the configured review chat
                if str(msg.get("chat", {}).get("id", "")) != chat_id:
                    continue

                # Skip messages sent before this process started
                if msg.get("date", 0) < _BOOT_TIME:
                    continue

                # Skip bot messages
                sender = msg.get("from") or {}
                if sender.get("is_bot"):
                    continue

                text = msg.get("text") or ""
                if not text:
                    continue

                # Resolve project context from replied-to message (if any)
                reply_to = msg.get("reply_to_message") or {}
                reply_msg_id: Optional[int] = reply_to.get("message_id")
                reply_pid = get_project_for_message(reply_msg_id) if reply_msg_id else None

                await _dispatch(token, chat_id, text, reply_pid)

        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            print(f"[review-poller] error: {exc}")
            await asyncio.sleep(10)
