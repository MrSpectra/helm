"""/health and /version."""
from __future__ import annotations

from fastapi import APIRouter

from helm_core import control, settings_store
from helm_core.config import DB_PATH, HELM_VERSION
from helm_core.db import db

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    ctrl = control.get_state(0)
    if ctrl["paused"]:
        run_state = "paused"
    elif ctrl["stop_after_current"]:
        run_state = "stopping"
    else:
        with db() as conn:
            has_running = conn.execute(
                "SELECT 1 FROM tasks WHERE status='in_progress' LIMIT 1"
            ).fetchone()
        run_state = "running" if has_running else "idle"
    return {
        "ok": True,
        "db": str(DB_PATH),
        "version": HELM_VERSION,
        "task_timeout_minutes": int(settings_store.get("task_timeout_minutes") or 30),
        "run_state": run_state,
        "paused": ctrl["paused"],
        "stop_after_current": ctrl["stop_after_current"],
        "pause_reason": ctrl["reason"],
    }


@router.get("/version")
def version() -> dict:
    return {"version": HELM_VERSION, "features": ["inbox", "ingest", "stats", "sse"]}


@router.get("/health/routes")
def health_routes() -> dict:
    """Статус регистрации модулей-роутов.

    Видно какие модули загрузились, а какие тихо упали при старте Helm.
    Раньше такие падения скрывались за try/except в register_routes — теперь
    сразу понятно когда что-то отвалилось (например, обрезанный edits.py).
    """
    from helm_core.routes import ROUTES_STATUS

    return {
        "ok": len(ROUTES_STATUS["failed"]) == 0,
        "registered_at": ROUTES_STATUS["registered_at"],
        "total": ROUTES_STATUS["total"],
        "ok_count": len(ROUTES_STATUS["ok"]),
        "failed_count": len(ROUTES_STATUS["failed"]),
        "ok": ROUTES_STATUS["ok"],
        "failed": ROUTES_STATUS["failed"],
    }
