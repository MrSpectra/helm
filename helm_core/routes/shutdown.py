"""
/shutdown/* — отложенное выключение ПК.

    POST /shutdown/start    {"seconds": int, "force": bool}
    POST /shutdown/cancel
    GET  /shutdown/status

Работает только на Windows (использует системный shutdown.exe).
"""
from __future__ import annotations

import platform
import subprocess
import threading
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(tags=["shutdown"], prefix="/shutdown")

_IS_WINDOWS = platform.system().lower().startswith("win")

_MIN_SECONDS = 10
_MAX_SECONDS = 24 * 3600

_lock = threading.Lock()
_state = {
    "scheduled": False,
    "target_ts": 0.0,
    "total_seconds": 0,
    "force": False,
}


class StartBody(BaseModel):
    seconds: int = Field(..., ge=1, le=_MAX_SECONDS)
    force: bool = False


def _run(cmd: list[str]) -> tuple[bool, str]:
    try:
        creationflags = 0x08000000 if _IS_WINDOWS else 0  # CREATE_NO_WINDOW
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=creationflags,
        )
        if res.returncode == 0:
            return True, (res.stdout or "").strip()
        return False, (res.stderr or res.stdout or f"exit {res.returncode}").strip()
    except FileNotFoundError:
        return False, "shutdown.exe не найден"
    except subprocess.TimeoutExpired:
        return False, "shutdown завис (timeout)"
    except Exception as e:  # noqa: BLE001
        return False, str(e)


@router.post("/start")
def shutdown_start(body: StartBody) -> dict:
    if not _IS_WINDOWS:
        raise HTTPException(status_code=400, detail="выключение работает только на Windows")

    if body.seconds < _MIN_SECONDS:
        raise HTTPException(
            status_code=400,
            detail=f"минимум {_MIN_SECONDS} секунд",
        )

    # Если таймер уже стоит — отменим, чтобы не было коллизий
    with _lock:
        if _state["scheduled"]:
            _run(["shutdown", "/a"])
            _state["scheduled"] = False

    cmd = ["shutdown", "/s", "/t", str(body.seconds)]
    if body.force:
        cmd.append("/f")

    ok, msg = _run(cmd)
    if not ok:
        raise HTTPException(status_code=500, detail=msg or "не удалось запустить shutdown")

    with _lock:
        _state["scheduled"] = True
        _state["total_seconds"] = body.seconds
        _state["target_ts"] = time.time() + body.seconds
        _state["force"] = body.force

    return {
        "ok": True,
        "scheduled": True,
        "seconds": body.seconds,
        "target_ts": _state["target_ts"],
    }


@router.post("/cancel")
def shutdown_cancel() -> dict:
    if not _IS_WINDOWS:
        raise HTTPException(status_code=400, detail="только Windows")

    ok, msg = _run(["shutdown", "/a"])

    with _lock:
        was_scheduled = _state["scheduled"]
        _state["scheduled"] = False
        _state["target_ts"] = 0.0
        _state["total_seconds"] = 0
        _state["force"] = False

    # shutdown /a может упасть если таймера не было — это не ошибка с точки
    # зрения пользователя, просто "нечего отменять"
    if not ok and was_scheduled:
        raise HTTPException(status_code=500, detail=msg)

    return {"ok": True, "was_scheduled": was_scheduled}


@router.get("/status")
def shutdown_status() -> dict:
    with _lock:
        scheduled = _state["scheduled"]
        target_ts = _state["target_ts"]
        total = _state["total_seconds"]
        force = _state["force"]

    remaining = 0
    if scheduled and target_ts > 0:
        remaining = int(target_ts - time.time())
        if remaining < 0:
            with _lock:
                _state["scheduled"] = False
                _state["target_ts"] = 0.0
                _state["total_seconds"] = 0
                _state["force"] = False
            scheduled = False
            remaining = 0

    return {
        "ok": True,
        "scheduled": scheduled,
        "remaining_seconds": remaining,
        "total_seconds": total,
        "target_ts": target_ts,
        "force": force,
        "platform_ok": _IS_WINDOWS,
    }
