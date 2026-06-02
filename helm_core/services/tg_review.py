"""Send structured review reports to the dedicated review Telegram chat.

The review chat is separate from the alerts chat (tg_chat).
Its chat_id is stored in settings as ``tg_review_chat``.
No-op if the setting is not configured.
"""
from __future__ import annotations

import json
import time
import urllib.request
from typing import Optional

from helm_core import settings_store

# In-memory map: Telegram message_id → project_id.
# Populated by send_review_report() when project_id is given.
# Used by the review poller to infer project context from message replies.
_msg_project_map: dict[int, int] = {}
_MAX_MAP_SIZE = 500  # prevent unbounded growth


def get_project_for_message(msg_id: int) -> Optional[int]:
    """Return the project_id linked to a review-chat message, or None."""
    return _msg_project_map.get(msg_id)


def build_review_report(
    *,
    session_id: int,
    project_name: str,
    tasks_done: int,
    tasks_failed: int,
    summary: str,
) -> str:
    """Build an HTML report string for the review chat."""
    ts = time.strftime("%H:%M")
    status_line = f"✅ {tasks_done} выполнено"
    if tasks_failed:
        status_line += f" · ❌ {tasks_failed} упало"

    lines = [
        f"📊 <b>Отчёт сессии #{session_id}</b> [{ts}]",
        f"Проект: <b>{project_name}</b>",
        status_line,
    ]
    if summary:
        lines.append("")
        lines.append(summary)

    lines += [
        "",
        "<i>Ответьте в этот чат чтобы направить инструкцию Ральфу:</i>",
        "• Любой текст → глобальная директива (скорректировать курс)",
        "• /task {описание} → создать задачу (ответом на этот отчёт)",
        "• /review_task {pid} {описание} → создать задачу явно",
        "• /review_start [pid] → возобновить работу",
        "• /review_pause [pid] → поставить на паузу",
    ]
    return "\n".join(lines)


def build_task_report(
    *,
    task_id: int,
    task_title: str,
    project_name: str,
    status: str,
    commit_sha: str = "",
    commit_msg: str = "",
    changed_files_json: str = "",
    error: str = "",
) -> str:
    """Build an HTML per-task completion report for the review chat."""
    import json as _json

    ts = time.strftime("%H:%M")
    icon = "✅" if status == "done" else "❌"
    verb = "выполнена" if status == "done" else "упала"

    def _esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    lines = [
        f"{icon} <b>Задача #{task_id}</b> {verb} [{ts}]",
        f"Проект: <b>{_esc(project_name)}</b>",
        f"<i>{_esc(task_title[:120])}</i>",
    ]

    if error:
        short_err = _esc(error.strip().splitlines()[0][:200])
        lines.append(f"⚠️ {short_err}")

    if commit_sha:
        msg_line = _esc((commit_msg or "(без сообщения)")[:120])
        lines.append(f"\n📦 Коммит: <code>{commit_sha[:10]}</code> - {msg_line}")

    if changed_files_json:
        try:
            files: list = _json.loads(changed_files_json)
            if files:
                lines.append(f"📝 Файлов изменено: {len(files)}")
                for f in files[:6]:
                    lines.append(f"  · <code>{_esc(f)}</code>")
                if len(files) > 6:
                    lines.append(f"  · …ещё {len(files) - 6}")
        except Exception:
            pass

    lines += [
        "",
        "<i>Ответьте текстом - директива Ральфу. /task {описание} - создать задачу в этом проекте.</i>",
    ]

    return "\n".join(lines)


def build_project_report(
    *,
    project_id: int,
    project_name: str,
    tasks_done: int,
    tasks_failed: int,
    tasks_total: int,
    commits: list | None = None,
    changed_files_count: int = 0,
    status: str = "archived",
) -> str:
    """Build an HTML project-completion report for the review chat."""
    ts = time.strftime("%H:%M")
    icon = "📦" if status == "archived" else "✅"
    verb = "архивирован" if status == "archived" else "завершён"

    def _esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    status_parts = [f"✅ {tasks_done} выполнено"]
    if tasks_failed:
        status_parts.append(f"❌ {tasks_failed} упало")
    tasks_other = tasks_total - tasks_done - tasks_failed
    if tasks_other > 0:
        status_parts.append(f"⏳ {tasks_other} не запущено")

    lines = [
        f"{icon} <b>Проект #{project_id} {verb}</b> [{ts}]",
        f"<b>{_esc(project_name)}</b>",
        " · ".join(status_parts),
    ]

    if commits:
        lines.append("")
        lines.append(f"📦 Коммитов: {len(commits)}")
        for c in commits[:5]:
            sha = (c.get("sha") or "")[:10]
            msg = _esc((c.get("msg") or c.get("message") or "")[:100])
            if sha:
                lines.append(f"  · <code>{sha}</code> {msg}")

    if changed_files_count:
        lines.append(f"📝 Файлов изменено: {changed_files_count}")

    lines += [
        "",
        "<i>Ответьте текстом - директива Ральфу. /task {описание} - создать задачу в этом проекте.</i>",
    ]
    return "\n".join(lines)


def send_review_report(msg: str, project_id: Optional[int] = None) -> Optional[int]:
    """Send msg to the review chat. Returns Telegram message_id on success, else None.

    When project_id is provided the sent message is registered in the
    in-memory map so the review poller can infer the project from replies.
    """
    token = str(settings_store.get("tg_token") or "").strip()
    chat = str(settings_store.get("tg_review_chat") or "").strip()
    if not token or not chat:
        return None
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = json.dumps({
        "chat_id": chat,
        "text": msg,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode("utf-8")
    try:
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read())
        msg_id: Optional[int] = (result.get("result") or {}).get("message_id")
        if msg_id and project_id is not None:
            global _msg_project_map
            if len(_msg_project_map) >= _MAX_MAP_SIZE:
                # Evict oldest half to keep memory bounded
                keys = list(_msg_project_map)
                for k in keys[: _MAX_MAP_SIZE // 2]:
                    del _msg_project_map[k]
            _msg_project_map[msg_id] = project_id
        return msg_id
    except Exception:
        return None
