"""Copy template/ into a project folder and launch Claude Code on Windows."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from fastapi import HTTPException

from helm_core.config import TEMPLATE_DIR
from helm_core.db import db


def bootstrap_project_folder(pid: int) -> Path:
    """Copy template into the project folder and write .helm.json."""
    with db() as conn:
        r = conn.execute(
            "SELECT path, name FROM projects WHERE id=?", (pid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "project not found")
    proj_path = Path(r["path"])
    proj_path.mkdir(parents=True, exist_ok=True)

    # scripts/ and .claude/ always refresh - template logic may evolve.
    # Other top-level items (CLAUDE.md, VISION.md, README.md) are copied only
    # if absent so user edits survive.
    ALWAYS_REFRESH = {"scripts", ".claude"}
    for item in TEMPLATE_DIR.iterdir():
        dest = proj_path / item.name
        if item.name in ALWAYS_REFRESH:
            if dest.exists():
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            if item.is_dir():
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)
            continue
        if dest.exists():
            continue
        if item.is_dir():
            shutil.copytree(item, dest)
        else:
            shutil.copy2(item, dest)

    helm_json = proj_path / ".helm.json"
    cfg = {
        "project_id": pid,
        "project_name": r["name"],
        "helm_url": "http://localhost:7777",
        "max_tasks_per_session": 20,
        "max_failed_in_row": 5,
        "task_timeout_minutes": 30,
    }
    helm_json.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return proj_path


def get_short_path_win(path: Path) -> str:
    """Return Windows 8.3 short path (no spaces/cyrillic). Fallback to original."""
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(32768)
        ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, len(buf))  # type: ignore[attr-defined]
        short = buf.value
        return short if short else str(path)
    except Exception:
        return str(path)


def launch_claude_win(work_bat: Path, cwd: Path) -> str:
    """Launch .bat in a new console. Returns the method that succeeded.

    Tries methods in order; the first one to succeed wins. Uses 8.3 short
    paths as a fallback for cyrillic/space-heavy paths.
    """
    errors: list[str] = []

    # 1. Windows Terminal (wt.exe) - native UTF-8, no Russian locale pain
    try:
        wt = shutil.which("wt")
        if wt:
            subprocess.Popen(
                [wt, "--title", "Helm", "cmd", "/k", str(work_bat)],
                cwd=str(cwd),
            )
            return "windows-terminal"
    except Exception as e:  # noqa: BLE001
        errors.append(f"windows-terminal: {e}")

    # 2. os.startfile - best with cyrillic (ShellExecute under the hood)
    try:
        os.startfile(str(work_bat))  # type: ignore[attr-defined]
        return "startfile"
    except Exception as e:  # noqa: BLE001
        errors.append(f"startfile: {e}")

    # 3. cmd /c start via list form (no shell=True - safe, no injection)
    try:
        bat_short = get_short_path_win(work_bat)
        cwd_short = get_short_path_win(cwd)
        subprocess.Popen(
            ["cmd.exe", "/c", "start", "helm", "/D", cwd_short, "cmd", "/k", bat_short],
            shell=False,
        )
        return "start-shell"
    except Exception as e:  # noqa: BLE001
        errors.append(f"start-shell: {e}")

    # 4. direct cmd.exe - short paths for reliability
    try:
        bat_short = get_short_path_win(work_bat)
        cwd_short = get_short_path_win(cwd)
        subprocess.Popen(
            ["cmd.exe", "/k", bat_short],
            cwd=cwd_short,
            creationflags=0x00000010,  # CREATE_NEW_CONSOLE
        )
        return "cmd-direct"
    except Exception as e:  # noqa: BLE001
        errors.append(f"cmd-direct: {e}")

    raise RuntimeError("все способы запуска упали: " + " | ".join(errors))
