"""/scope — обнаружение проектов в Desktop + Documents и быстрый их запуск.

Сканит две корневые папки (~/Desktop, ~/Documents) на глубину 2, находит git
репозитории и собирает по ним метрики: branch, dirty, ahead/behind, последний
коммит, тип проекта (node/python/rust/go), наличие README/PR-маркеров. Кеш на
60 сек чтобы не дёргать git каждую секунду.

Используется в Chat view (панель "Чем заняться?") и для AI-промпта где Claude
получает реальный срез репо состояния и может предложить чем заняться.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/scope", tags=["scope"])

_CACHE: dict = {"ts": 0.0, "data": None}
_CACHE_TTL = 60.0

# Папки которые мы заведомо не хотим сканить (тяжёлые/мусорные).
_SKIP_NAMES = {
    "node_modules", ".venv", "venv", "__pycache__", ".git", ".idea",
    ".vscode", "dist", "build", "target", ".next", ".cache", "out",
}


def _git(repo: Path, args: list[str], timeout: int = 6) -> str:
    """Тонкая обёртка над git: возвращает stdout, на ошибке пустую строку."""
    creationflags = 0
    if sys.platform == "win32":
        creationflags = 0x08000000  # CREATE_NO_WINDOW — без мигающего cmd
    try:
        r = subprocess.run(
            ["git", *args],
            cwd=str(repo),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=timeout,
            creationflags=creationflags,
        )
        return r.stdout.strip()
    except Exception:
        return ""


def _detect_kind(p: Path) -> str:
    if (p / "package.json").exists():
        return "node"
    if (p / "pyproject.toml").exists() or (p / "requirements.txt").exists():
        return "python"
    if (p / "Cargo.toml").exists():
        return "rust"
    if (p / "go.mod").exists():
        return "go"
    if (p / "index.html").exists():
        return "web"
    if (p / "Dockerfile").exists():
        return "docker"
    return "?"


def _inspect_repo(p: Path) -> dict:
    # Symbolic-ref не возвращает "HEAD" в detached state — он fail'ит.
    branch = _git(p, ["symbolic-ref", "--short", "HEAD"])
    if not branch:
        # Detached HEAD или пустой репо.
        rev = _git(p, ["rev-parse", "--short", "HEAD"])
        branch = ("(detached " + rev + ")") if rev else "(empty)"
    status = _git(p, ["status", "--porcelain"])
    last = _git(p, ["log", "-1", "--pretty=format:%s||%cr||%h"])
    msg = ""
    when = ""
    sha = ""
    if last:
        parts = last.split("||")
        msg = parts[0] if parts else ""
        when = parts[1] if len(parts) > 1 else ""
        sha = parts[2] if len(parts) > 2 else ""
    ahead = behind = 0
    ab = _git(p, ["rev-list", "--left-right", "--count", "HEAD...@{u}"])
    if ab:
        try:
            a, b = ab.split()
            ahead, behind = int(a), int(b)
        except Exception:
            pass
    dirty = bool(status)
    files_changed = len(status.splitlines()) if status else 0

    # Review-сигналы: репо НЕ на main/master AND есть незакоммиченное ИЛИ ahead.
    # Это эвристика "что-то на ревью / в работе" без необходимости в gh CLI.
    on_main = branch in ("main", "master") or branch.startswith("(")
    has_review_signals = (not on_main) and (dirty or ahead > 0)

    return {
        "path": str(p),
        "name": p.name,
        "kind": _detect_kind(p),
        "branch": branch,
        "dirty": dirty,
        "files_changed": files_changed,
        "ahead": ahead,
        "behind": behind,
        "last_commit": msg,
        "last_commit_when": when,
        "last_commit_sha": sha,
        "review_signals": has_review_signals,
        "is_repo": True,
    }


def _inspect_project(p: Path) -> dict:
    """Не-git проект — папка с package.json/pyproject.toml/etc."""
    return {
        "path": str(p),
        "name": p.name,
        "kind": _detect_kind(p),
        "branch": "(no git)",
        "dirty": False,
        "files_changed": 0,
        "ahead": 0,
        "behind": 0,
        "last_commit": "",
        "last_commit_when": "",
        "last_commit_sha": "",
        "review_signals": False,
        "is_repo": False,
    }


_PROJECT_MARKERS = (
    "package.json", "pyproject.toml", "requirements.txt",
    "Cargo.toml", "go.mod", "Gemfile", "composer.json",
    "Dockerfile", ".helm.json",
)


def _is_project(p: Path) -> bool:
    """Папка с признаком проекта (но без .git)."""
    if not p.is_dir():
        return False
    for marker in _PROJECT_MARKERS:
        if (p / marker).exists():
            return True
    return False


def _scan_root(root: Path, depth: int = 3) -> list[dict]:
    """Найти git-репо и проекты внутри ``root`` (BFS до depth)."""
    found: list[dict] = []
    if not root.exists() or not root.is_dir():
        return found

    queue: list[tuple[Path, int]] = [(root, 0)]
    visited: set[str] = set()
    while queue:
        cur, d = queue.pop(0)
        try:
            real = str(cur.resolve())
        except Exception:
            real = str(cur)
        if real in visited:
            continue
        visited.add(real)

        # Если сама папка — git-репо, добавляем и НЕ идём вглубь (.git/HEAD ловится).
        if (cur / ".git").exists():
            try:
                found.append(_inspect_repo(cur))
            except Exception:
                pass
            continue

        # Не git, но похоже на проект — добавляем как not-a-repo, не уходим вглубь.
        if d > 0 and _is_project(cur):
            try:
                found.append(_inspect_project(cur))
            except Exception:
                pass
            continue

        if d >= depth:
            continue

        try:
            for child in cur.iterdir():
                if not child.is_dir():
                    continue
                if child.name.startswith(".") or child.name.startswith("$"):
                    continue
                if child.name in _SKIP_NAMES:
                    continue
                queue.append((child, d + 1))
        except (PermissionError, OSError):
            continue

    return found


def _default_roots() -> list[Path]:
    home = Path.home()
    out: list[Path] = []
    for name in ("Desktop", "Documents"):
        p = home / name
        if p.exists():
            out.append(p)
    return out


# ── Endpoints ────────────────────────────────────────────────
@router.get("/scan")
async def scan(force: bool = False) -> dict:
    """Просканировать Desktop+Documents и вернуть список проектов с git-статусом.

    Кеш 60 сек. Передай ``?force=1`` чтобы пересчитать сразу.
    """
    now = time.time()
    if not force and _CACHE.get("data") and (now - float(_CACHE.get("ts") or 0)) < _CACHE_TTL:
        return _CACHE["data"]

    roots = _default_roots()
    repos: list[dict] = []
    for r in roots:
        repos.extend(_scan_root(r, depth=2))

    # Дедуп по абсолютному пути.
    seen: set[str] = set()
    unique: list[dict] = []
    for r in repos:
        if r["path"] in seen:
            continue
        seen.add(r["path"])
        unique.append(r)

    # Сортировка: dirty/ahead вперёд, потом по свежести коммита (грубо).
    unique.sort(key=lambda x: (
        0 if x["dirty"] else 1,
        0 if x["ahead"] > 0 else 1,
        x["name"].lower(),
    ))

    summary = {
        "total": len(unique),
        "git": sum(1 for r in unique if r.get("is_repo")),
        "dirty": sum(1 for r in unique if r["dirty"]),
        "ahead": sum(1 for r in unique if r["ahead"] > 0),
        "behind": sum(1 for r in unique if r["behind"] > 0),
        "review_signals": sum(1 for r in unique if r.get("review_signals")),
    }
    data = {
        "scanned_at": now,
        "roots": [str(r) for r in roots],
        "repos": unique,
        "summary": summary,
    }
    _CACHE["ts"] = now
    _CACHE["data"] = data
    return data


class LaunchIn(BaseModel):
    path: str
    action: str = "explorer"  # explorer | code | terminal


@router.post("/launch")
async def launch(payload: LaunchIn) -> dict:
    """Открыть проект в Explorer/VS Code/терминале."""
    p = Path(payload.path)
    if not p.exists() or not p.is_dir():
        raise HTTPException(404, "директория не найдена")

    action = (payload.action or "explorer").lower()
    try:
        if action == "code":
            # VS Code: на Windows нужно shell=True чтобы нашёл `code.cmd`
            if sys.platform == "win32":
                subprocess.Popen(f'code "{p}"', shell=True)
            else:
                subprocess.Popen(["code", str(p)])
            return {"ok": True, "action": action, "path": str(p)}

        if action == "terminal":
            # Унифицировано через services.terminal_launcher — UTF-8 + wt.exe.
            from helm_core.services.terminal_launcher import launch_terminal
            info = launch_terminal(project_path=str(p), command_line="",
                                   title=f"Helm :: {p.name}", keep_open=False)
            return {"ok": True, "action": action, "path": str(p), **info}

        if action == "claude":
            # Унифицировано через services.terminal_launcher — те же UTF-8 гарантии
            # что и у кнопки CLAUDE из дашборда.
            from helm_core.services.terminal_launcher import launch_terminal
            claude_bin = os.environ.get("HELM_CLAUDE",
                                        os.environ.get("HELM_P_CLAUDE", "claude"))
            info = launch_terminal(
                project_path=str(p),
                command_line=f"{claude_bin} --dangerously-skip-permissions",
                title=f"Helm :: {p.name}",
                keep_open=True,
            )
            return {"ok": True, "action": action, "path": str(p), **info}

        # explorer / Finder
        if sys.platform == "win32":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return {"ok": True, "action": action, "path": str(p)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"запуск провалился: {e}") from e


@router.get("/summary-prompt")
async def summary_prompt() -> dict:
    """Готовый текстовый промпт-«срез» для отправки в чат как контекст.

    Вернёт компактный markdown с состоянием всех найденных репо. Фронт может
    подмешать его перед сообщением "Чем заняться?".
    """
    data = await scan()
    lines: list[str] = []
    lines.append("# Срез текущих проектов\n")
    lines.append(
        f"Всего репо: {data['summary']['total']} · dirty: {data['summary']['dirty']} · "
        f"ahead: {data['summary']['ahead']} · behind: {data['summary']['behind']}\n"
    )
    for r in data["repos"]:
        flags: list[str] = []
        if r["dirty"]:
            flags.append(f"DIRTY({r['files_changed']})")
        if r["ahead"]:
            flags.append(f"+{r['ahead']}")
        if r["behind"]:
            flags.append(f"-{r['behind']}")
        if r.get("review_signals"):
            flags.append("REVIEW?")
        flag_s = (" [" + " ".join(flags) + "]") if flags else ""
        lines.append(
            f"- **{r['name']}** ({r['kind']}, `{r['branch']}`){flag_s} — "
            f"_{r['last_commit'] or '—'}_ {r['last_commit_when'] or ''}"
        )
    return {"prompt": "\n".join(lines)}
