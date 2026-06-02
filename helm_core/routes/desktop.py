"""/desktop/open — launch Helm as a PyWebView desktop window."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter

from helm_core.config import CORE_DIR

router = APIRouter(tags=["desktop"])


@router.post("/desktop/open")
async def desktop_open() -> dict:
    desktop_script = CORE_DIR / "helm_desktop.py"
    if not desktop_script.exists():
        return {"ok": False, "error": "helm_desktop.py не найден"}

    venv_pythonw: Path = CORE_DIR / ".venv" / "Scripts" / "pythonw.exe"
    python = str(venv_pythonw) if venv_pythonw.exists() else sys.executable

    DETACHED = 0x00000008
    CREATE_NO_WINDOW = 0x08000000
    subprocess.Popen(
        [python, str(desktop_script)],
        creationflags=DETACHED | CREATE_NO_WINDOW,
        close_fds=True,
    )
    return {"ok": True}
