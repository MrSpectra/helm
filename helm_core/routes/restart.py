"""POST /restart    - полный перезапуск Helm-сервера (FastAPI/uvicorn).
POST /restart-app   - перезапуск desktop-приложения Helm (pywebview окно + трей).

Сервер: пишем bat-файл в temp, он ждёт 3 сек, добивает оставшиеся
process'ы `python -m helm_core` и запускает сервер заново. Текущий
процесс самоуничтожается через os._exit(0). Клиент ждёт пока /health
снова ответит.

Приложение: убиваем процессы `helm_desktop.py` и `helm_tray.py`
(сам сервер не трогаем!) и запускаем `pythonw helm_desktop.py` заново.
Возвращаем PID убитых и нового процесса - бот может проверить.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(tags=["system"])

CORE_DIR = Path(__file__).resolve().parent.parent.parent  # .../Helm/core
DESKTOP_SCRIPT = CORE_DIR / "helm_desktop.py"
TRAY_SCRIPT = CORE_DIR / "helm_tray.py"

# Прячем cmd-окно у subprocess.run на Windows.
_CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _find_python(prefer_windowless: bool = True) -> str:
    """Ищем pythonw.exe (без окна), иначе python.exe venv, иначе sys.executable."""
    venv_pythonw = CORE_DIR / ".venv" / "Scripts" / "pythonw.exe"
    venv_python = CORE_DIR / ".venv" / "Scripts" / "python.exe"
    if prefer_windowless and venv_pythonw.exists():
        return str(venv_pythonw)
    if venv_python.exists():
        return str(venv_python)
    if venv_pythonw.exists():
        return str(venv_pythonw)
    return sys.executable


def _list_pids_by_cmd(needle: str) -> list[int]:
    """PIDs процессов где CommandLine содержит needle (case-insensitive)."""
    needle_low = needle.lower()
    pids: list[int] = []
    try:
        r = subprocess.run(
            ["wmic", "process", "get", "ProcessId,CommandLine", "/format:csv"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10,
            creationflags=_CREATE_NO_WINDOW,
        )
    except Exception:  # noqa: BLE001
        return pids
    for line in r.stdout.splitlines():
        line = line.strip()
        if not line or "ProcessId" in line:
            continue
        # csv: Node,CommandLine,ProcessId
        parts = line.rsplit(",", 1)
        if len(parts) != 2:
            continue
        cmd_part, pid_part = parts
        if needle_low not in cmd_part.lower():
            continue
        if not pid_part.strip().isdigit():
            continue
        pids.append(int(pid_part.strip()))
    return pids


def _kill_pids(pids: list[int]) -> list[int]:
    killed: list[int] = []
    for pid in pids:
        try:
            r = subprocess.run(
                ["taskkill", "/F", "/PID", str(pid)],
                capture_output=True, text=True, timeout=5,
                creationflags=_CREATE_NO_WINDOW,
            )
            if r.returncode == 0:
                killed.append(pid)
        except Exception:  # noqa: BLE001
            pass
    return killed


def trigger_restart(reason: str = "", notify: bool = True) -> int:
    """Спавнит detached-хелпер, который через ~4 сек поднимет свежий helm_core.

    НЕ убивает текущий процесс сам - это делает вызывающая сторона
    (эндпоинт через call_later os._exit, авто-watcher напрямую). Возвращает PID
    текущего процесса. Используется и кнопкой /restart, и авто-рестартом.
    """
    py = _find_python()
    my_pid = os.getpid()

    if notify:
        try:
            from helm_core.services.tg_alert import send_tg_alert
            tail = f" ({reason})" if reason else ""
            send_tg_alert(
                f"🔴 <b>Helm рестарт</b>{tail}\n"
                f"<code>pid {my_pid} → завершаюсь, новый процесс через ~5 сек</code>"
            )
        except Exception as e:  # noqa: BLE001
            print(f"[restart] tg notify failed: {e}")

    # Python-скрипт вместо bat - нет cmd.exe, нет консольных окон
    script = (
        "import os, sys, time, subprocess\n"
        f"time.sleep(3)\n"
        f"try:\n"
        f"    subprocess.run(['taskkill', '/F', '/PID', '{my_pid}'],\n"
        f"        capture_output=True, creationflags=0x08000000)\n"
        f"except Exception:\n"
        f"    pass\n"
        f"time.sleep(1)\n"
        f"subprocess.Popen(\n"
        f"    [r'{py}', '-m', 'helm_core'],\n"
        f"    cwd=r'{CORE_DIR}',\n"
        f"    creationflags=0x08000008,\n"
        f"    close_fds=True,\n"
        f"    stdout=subprocess.DEVNULL,\n"
        f"    stderr=subprocess.DEVNULL,\n"
        f"    stdin=subprocess.DEVNULL,\n"
        f")\n"
    )
    script_path = os.path.join(tempfile.gettempdir(), "helm_server_restart.py")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script)

    subprocess.Popen(
        [py, script_path],
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | 0x08000000,
        close_fds=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    return my_pid


@router.post("/restart")
async def restart_server() -> dict:
    """Инициирует полный перезапуск Helm-сервера. Ответ придёт до рестарта."""
    try:
        my_pid = trigger_restart(reason="manual", notify=True)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
    asyncio.get_event_loop().call_later(0.5, lambda: os._exit(0))
    return {"ok": True, "message": "Restarting Helm server...", "old_pid": my_pid}


@router.post("/restart-app")
async def restart_app() -> dict:
    """Рестарт desktop-приложения Helm (pywebview окно + трей).

    Сервер 7777 не трогаем - продолжает работать без перерыва.
    """
    if not DESKTOP_SCRIPT.exists():
        return {"ok": False, "error": f"helm_desktop.py not found: {DESKTOP_SCRIPT}"}

    # 1. Найти живые процессы pywebview-окна и трея
    desk_pids = _list_pids_by_cmd("helm_desktop.py")
    tray_pids = _list_pids_by_cmd("helm_tray.py")
    target_pids = list(set(desk_pids + tray_pids))

    # Не убивать самого себя если вдруг попали (мы в helm_core, не в desktop)
    target_pids = [p for p in target_pids if p != os.getpid()]

    # 2. Убить
    killed = _kill_pids(target_pids)

    # 3. Подождать чтобы pywebview окончательно отпустил окна
    time.sleep(1.0)

    # 4. Запустить заново
    py = _find_python(prefer_windowless=True)
    try:
        proc = subprocess.Popen(
            [py, str(DESKTOP_SCRIPT)],
            cwd=str(CORE_DIR),
            creationflags=(
                subprocess.DETACHED_PROCESS
                | subprocess.CREATE_NEW_PROCESS_GROUP
                | 0x08000000  # CREATE_NO_WINDOW
            ),
            close_fds=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        new_pid = proc.pid
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"spawn failed: {e}", "killed": killed}

    # 5. Дать процессу 1 сек подняться и проверить что не упал сразу
    time.sleep(1.2)
    alive = True
    try:
        if proc.poll() is not None:
            alive = False
    except Exception:  # noqa: BLE001
        pass

    return {
        "ok": alive,
        "killed": killed,
        "killed_count": len(killed),
        "new_pid": new_pid,
        "alive": alive,
    }
