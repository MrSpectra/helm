"""Sync hook: закрывать баги в БД телеграм-бота когда соответствующий
проект в Helm переходит в финальный статус (ready/archived).

Каждый баг в bot.db имеет колонку `helm_project_id` - её ставит
bot/handlers/bug_helm.py при выгрузке. Когда Helm помечает проект как
готовый или архивный - мы заходим в bot.db и закрываем все open-баги
с таким helm_project_id.

Best-effort: ошибки логируются и не пробрасываются - sync не должен
ломать основной поток обновления проекта.
"""
from __future__ import annotations

import logging
import sqlite3
import time

from helm_core.config import BOT_DB_PATH as BOT_DB

logger = logging.getLogger(__name__)


def list_bot_bugs() -> list[dict]:
    """Возвращает все open-баги из bot.db. Каждый - dict с базовыми полями.
    Если bot.db не существует - пустой список."""
    if not BOT_DB.exists():
        return []
    try:
        con = sqlite3.connect(str(BOT_DB), timeout=3.0)
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute(
                "SELECT id, title, description, priority, status, "
                "helm_project_id, project, file_path, created, updated "
                "FROM bugs WHERE status='open' ORDER BY id DESC LIMIT 500"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        logger.warning("bot_sync.list_bot_bugs failed: %s", e)
        return []


def insert_bot_bug(title: str, description: str, helm_project_id: int | None = None,
                   priority: str = "medium", project: str = "") -> dict:
    """Вставляет новый баг в bot.db. Идемпотентно: если уже есть открытый баг
    с тем же helm_project_id - возвращает его id без дубля."""
    if not BOT_DB.exists():
        return {"ok": False, "detail": "bot.db not found"}
    try:
        con = sqlite3.connect(str(BOT_DB), timeout=3.0)
        try:
            if helm_project_id:
                existing = con.execute(
                    "SELECT id FROM bugs WHERE helm_project_id=? AND status='open'",
                    (helm_project_id,),
                ).fetchone()
                if existing:
                    return {"ok": True, "id": existing[0], "duplicate": True}
            cur = con.execute(
                "INSERT INTO bugs(title, description, priority, project, status, "
                "helm_project_id) VALUES (?, ?, ?, ?, 'open', ?)",
                (title[:500], description[:4000], priority, project[:120], helm_project_id),
            )
            con.commit()
            return {"ok": True, "id": cur.lastrowid, "duplicate": False}
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        logger.warning("bot_sync.insert_bot_bug failed: %s", e)
        return {"ok": False, "detail": str(e)[:200]}


def delete_bot_bug(bug_id: int) -> dict:
    """Полное удаление бага из bot.db."""
    if not BOT_DB.exists():
        return {"ok": False, "detail": "bot.db not found"}
    try:
        con = sqlite3.connect(str(BOT_DB), timeout=3.0)
        try:
            con.execute("DELETE FROM bugs WHERE id=?", (bug_id,))
            con.commit()
            return {"ok": True}
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": str(e)[:200]}


def close_bugs_for_project(project_id: int) -> dict:
    """Закрывает все open-баги в bot.db связанные с данным Helm project_id.

    Возвращает {"ok": bool, "closed": int, "detail": str?}.
    Никогда не кидает - все ошибки заворачиваются.
    """
    if project_id is None or project_id <= 0:
        return {"ok": False, "closed": 0, "detail": "bad project_id"}
    if not BOT_DB.exists():
        return {"ok": False, "closed": 0, "detail": f"bot.db not found at {BOT_DB}"}
    try:
        # Используем короткий таймаут чтобы не зависнуть если бот пишет в БД
        con = sqlite3.connect(str(BOT_DB), timeout=3.0)
        try:
            cur = con.execute(
                "SELECT id FROM bugs WHERE helm_project_id=? AND status='open'",
                (project_id,),
            )
            ids = [r[0] for r in cur.fetchall()]
            if not ids:
                return {"ok": True, "closed": 0}
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            con.execute(
                "UPDATE bugs SET status='closed', updated=? "
                "WHERE helm_project_id=? AND status='open'",
                (now, project_id),
            )
            con.commit()
            logger.info(
                "bot_sync: closed %d bug(s) for helm project %d (ids=%s)",
                len(ids), project_id, ids,
            )
            return {"ok": True, "closed": len(ids), "ids": ids}
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        logger.warning("bot_sync: failed for project %s: %s", project_id, e)
        return {"ok": False, "closed": 0, "detail": str(e)[:200]}
