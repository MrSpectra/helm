"""Единая точка запуска внешних терминалов с правильной кодировкой UTF-8.

Используется во всех роутах, которым нужно открыть отдельное окно терминала
для пользователя (edits, scope, future). Раньше каждый роут делал это
по-своему — кто-то с chcp, кто-то без, никто с wt.exe — и кириллица в окне
Claude/PowerShell слетала.

Главные принципы:
  • Bat-обёртка с полным UTF-8 пакетом: chcp 65001 + PYTHONUTF8 + IO.
  • Приоритет: Windows Terminal (wt.exe) → cmd через os.startfile → cmd /c start
    → CREATE_NEW_CONSOLE. Каждый шаг с try/except, ошибки накапливаются.
  • На macOS/Linux — последовательный перебор популярных терминалов.

Возвращает dict с ключами:
  method  — какой путь сработал (wt-bat, startfile-bat, start-shell, cmd-direct,
            macos-terminal, linux-<emulator>, ...)
  bat     — путь к сгенерированному .bat (только Windows)
  errors  — список не-сработавших попыток (для дебага)
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from helm_core.config import DATA_DIR

# Папка для одноразовых .bat файлов запуска
_LAUNCH_DIR: Path = Path(DATA_DIR) / "launch" / "_bat"

# UTF-8 преамбула для всех Windows-bat: chcp + python utf-8 переменные.
# PYTHONLEGACYWINDOWSSTDIO=0 — чтобы Python (если запустится внутри) не падал
# в legacy-режим; PYTHONIOENCODING/PYTHONUTF8 для гарантии utf-8 в трубах.
_WIN_UTF8_PREAMBLE = (
    "@echo off\r\n"
    "chcp 65001 >nul 2>&1\r\n"
    "set PYTHONUTF8=1\r\n"
    "set PYTHONIOENCODING=utf-8\r\n"
    "set PYTHONLEGACYWINDOWSSTDIO=0\r\n"
)


def _make_bat(project_path: str, command_line: str, title: str | None = None,
              keep_open: bool = True) -> Path:
    """Генерирует одноразовый .bat-файл с UTF-8 преамбулой и нужной командой."""
    _LAUNCH_DIR.mkdir(parents=True, exist_ok=True)
    bat_path = _LAUNCH_DIR / f"launch-{int(time.time())}-{os.getpid()}.bat"
    title_line = f'title {title}\r\n' if title else ""
    tail = (
        "\r\necho.\r\n"
        "echo [helm] сессия завершена\r\n"
        "pause\r\n"
    ) if keep_open else ""
    body = (
        _WIN_UTF8_PREAMBLE
        + title_line
        + f'cd /d "{project_path}"\r\n'
        + f"{command_line}\r\n"
        + tail
    )
    bat_path.write_text(body, encoding="utf-8-sig")
    return bat_path


def launch_terminal(project_path: str, command_line: str = "",
                    title: str | None = None, keep_open: bool = True) -> dict:
    """Открывает новое окно терминала в указанной директории и (опц.)
    запускает в нём команду.

    Args:
        project_path: cwd для нового окна (должна существовать).
        command_line: что запустить внутри (например, ``claude --dangerously-skip-permissions``).
                      Пустая строка — просто открыть терминал в нужной папке.
        title: заголовок окна (только Windows).
        keep_open: после завершения команды держать окно открытым (pause). Только Windows.

    Returns:
        {"method": "...", "bat": "...", "errors": [...]}
    """
    if not project_path or not Path(project_path).exists():
        raise FileNotFoundError(f"директория не существует: {project_path}")

    if sys.platform == "win32":
        return _launch_windows(project_path, command_line, title, keep_open)
    elif sys.platform == "darwin":
        return _launch_macos(project_path, command_line)
    else:
        return _launch_linux(project_path, command_line)


# ── Windows ──────────────────────────────────────────────────────────
def _launch_windows(project_path: str, command_line: str,
                    title: str | None, keep_open: bool) -> dict:
    errors: list[str] = []

    bat_title = title or f"Helm :: {Path(project_path).name}"
    try:
        bat_path = _make_bat(project_path, command_line, title=bat_title, keep_open=keep_open)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"не удалось создать bat: {e}") from e

    # 1) Windows Terminal — UTF-8, нормальный рендер, табы, копипаста.
    wt_exe = shutil.which("wt") or shutil.which("wt.exe")
    if wt_exe:
        try:
            subprocess.Popen(
                [wt_exe, "-d", project_path, "cmd.exe", "/k", str(bat_path)],
                shell=False,
            )
            return {"method": "wt-bat", "bat": str(bat_path), "errors": errors}
        except Exception as e:  # noqa: BLE001
            errors.append(f"wt-bat: {e}")

    # 2) os.startfile на bat — родной cmd, но bat уже с UTF-8 преамбулой.
    try:
        os.startfile(str(bat_path))  # type: ignore[attr-defined]
        return {"method": "startfile-bat", "bat": str(bat_path), "errors": errors}
    except Exception as e:  # noqa: BLE001
        errors.append(f"startfile-bat: {e}")

    # 3) cmd /c start — классика
    try:
        subprocess.Popen(
            ["cmd.exe", "/c", "start", "helm-claude", "/D",
             project_path, "cmd", "/k", str(bat_path)],
            shell=False,
        )
        return {"method": "start-shell", "bat": str(bat_path), "errors": errors}
    except Exception as e:  # noqa: BLE001
        errors.append(f"start-shell: {e}")

    # 4) CREATE_NEW_CONSOLE напрямую
    try:
        subprocess.Popen(
            ["cmd.exe", "/k", str(bat_path)],
            cwd=project_path,
            creationflags=0x00000010,  # CREATE_NEW_CONSOLE
        )
        return {"method": "cmd-direct", "bat": str(bat_path), "errors": errors}
    except Exception as e:  # noqa: BLE001
        errors.append(f"cmd-direct: {e}")

    raise RuntimeError("не удалось открыть терминал на Windows: " + " | ".join(errors))


# ── macOS ────────────────────────────────────────────────────────────
def _launch_macos(project_path: str, command_line: str) -> dict:
    safe_path = project_path.replace('"', '\\"')
    if command_line:
        safe_cmd = command_line.replace('"', '\\"')
        script = f'tell application "Terminal" to do script "cd \\"{safe_path}\\" && {safe_cmd}"'
    else:
        script = f'tell application "Terminal" to do script "cd \\"{safe_path}\\""'
    subprocess.Popen(["osascript", "-e", script])
    return {"method": "macos-terminal", "errors": []}


# ── Linux ────────────────────────────────────────────────────────────
def _launch_linux(project_path: str, command_line: str) -> dict:
    errors: list[str] = []
    quoted = shlex.quote(project_path)
    if command_line:
        shell_cmd = f"cd {quoted} && {command_line}; exec $SHELL"
    else:
        shell_cmd = f"cd {quoted}; exec $SHELL"

    candidates = [
        ["x-terminal-emulator", "-e", "bash", "-lc", shell_cmd],
        ["gnome-terminal", "--", "bash", "-lc", shell_cmd],
        ["konsole", "-e", "bash", "-lc", shell_cmd],
        ["xterm", "-e", "bash", "-lc", shell_cmd],
        ["alacritty", "-e", "bash", "-lc", shell_cmd],
        ["kitty", "bash", "-lc", shell_cmd],
    ]
    for cmd in candidates:
        binary = cmd[0]
        if not shutil.which(binary):
            continue
        try:
            subprocess.Popen(cmd)
            return {"method": f"linux-{binary}", "errors": errors}
        except Exception as e:  # noqa: BLE001
            errors.append(f"{binary}: {e}")

    raise RuntimeError("не удалось открыть терминал на Linux: " + " | ".join(errors or ["нет ни одного известного эмулятора"]))
