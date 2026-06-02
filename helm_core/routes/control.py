"""/control - pause / resume / stop-after-current for the task loop.

All endpoints accept ``project_id = 0`` (or omitted) to target the global
switch that applies on top of per-project state.
"""
from __future__ import annotations

from fastapi import APIRouter

from helm_core import control
from helm_core.events import log_event
from helm_core.models import ControlAction


def _tray_notify(title: str, message: str) -> None:
    """Вызвать tray_notify из helm_tray если трей запущен (lazy import)."""
    try:
        from helm_tray import tray_notify  # type: ignore
        tray_notify(title, message)
    except Exception:  # noqa: BLE001
        pass

router = APIRouter(tags=["control"])


@router.get("/control/state")
def control_state(project_id: int = 0) -> dict:
    return control.get_state(project_id)


@router.post("/control/pause")
async def control_pause(body: ControlAction) -> dict:
    pid = body.project_id or 0
    reason = body.reason or ""
    row = control.pause(pid, reason=reason)
    await log_event(
        pid if pid > 0 else None,
        None,
        "control.paused",
        {"scope": "global" if pid == 0 else "project", "reason": reason},
    )
    return {"ok": True, "state": row}


@router.post("/control/resume")
async def control_resume(body: ControlAction) -> dict:
    pid = body.project_id or 0
    row = control.resume(pid)
    await log_event(
        pid if pid > 0 else None,
        None,
        "control.resumed",
        {"scope": "global" if pid == 0 else "project"},
    )
    return {"ok": True, "state": row}


@router.post("/control/stop-after-current")
async def control_stop_after(body: ControlAction) -> dict:
    pid = body.project_id or 0
    reason = body.reason or ""
    row = control.stop_after_current(pid, reason=reason)
    await log_event(
        pid if pid > 0 else None,
        None,
        "control.stop_after_current",
        {"scope": "global" if pid == 0 else "project", "reason": reason},
    )
    return {"ok": True, "state": row}


@router.post("/control/restart")
async def control_restart() -> dict:
    """Рестарт сервера через pythonw.exe-скрипт (без cmd/bat, без консольных окон)."""
    import asyncio
    import os
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    await log_event(None, None, "control.restart", {"scope": "global"})

    core_dir = Path(__file__).resolve().parent.parent.parent  # .../Helm/core
    venv_pythonw = core_dir / ".venv" / "Scripts" / "pythonw.exe"
    venv_python  = core_dir / ".venv" / "Scripts" / "python.exe"
    # pythonw = без консольного окна; python как fallback
    py_server = str(venv_pythonw) if venv_pythonw.exists() else (
                str(venv_python)  if venv_python.exists()  else sys.executable)
    # Для запуска скрипта-рестартёра тоже pythonw
    py_runner = py_server

    my_pid = os.getpid()

    # Python-скрипт вместо bat: нет cmd.exe → нет консольных окон
    script = (
        "import os, sys, time, subprocess\n"
        f"time.sleep(2)\n"
        f"try:\n"
        f"    if sys.platform == 'win32':\n"
        f"        subprocess.run(['taskkill', '/F', '/PID', '{my_pid}'],\n"
        f"            capture_output=True, creationflags=0x08000000)\n"
        f"    else:\n"
        f"        os.kill({my_pid}, 9)\n"
        f"except Exception:\n"
        f"    pass\n"
        f"time.sleep(1)\n"
        f"subprocess.Popen(\n"
        f"    [r'{py_server}', '-m', 'helm_core'],\n"
        f"    cwd=r'{core_dir}',\n"
        f"    creationflags=0x08000008,\n"  # DETACHED | CREATE_NO_WINDOW
        f"    close_fds=True,\n"
        f"    stdout=subprocess.DEVNULL,\n"
        f"    stderr=subprocess.DEVNULL,\n"
        f"    stdin=subprocess.DEVNULL,\n"
        f")\n"
    )
    script_path = os.path.join(tempfile.gettempdir(), "helm_restart_helper.py")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script)

    _NO_WIN   = 0x08000000
    _DETACHED = 0x00000008
    _NEW_GRP  = 0x00000200

    try:
        subprocess.Popen(
            [py_runner, script_path],
            creationflags=_DETACHED | _NEW_GRP | _NO_WIN,
            close_fds=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}

    _tray_notify("Helm перезапущен", "✓ Сервер поднялся")

    async def _die() -> None:
        await asyncio.sleep(0.5)
        os._exit(0)

    asyncio.create_task(_die())  # noqa: RUF006
    return {"ok": True, "restarting": True, "pid": my_pid}
