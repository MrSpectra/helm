"""GitHub + git integration via the `gh` CLI and `git` binary.

Тонкая обёртка. Никаких токенов не храним — пользователь один раз делает
``gh auth login``, дальше ``gh`` сам знает credentials и git тоже.

Все функции возвращают словарь ``{"ok": bool, "detail": str, ...}``. Никогда
не кидают исключения наружу — вызовы в finalize-флоу не должны ронять
сервер, если у пользователя нет git/gh.

Проверка окружения: ``ensure_gh_ready()`` — вызываем в начале любой
операции, которая требует ``gh``. Возвращает ok=False с понятным
текстом, чтобы UI/Telegram могли показать причину.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

# ── низкоуровневые хелперы ───────────────────────────────────────────────


def _run(
    args: list[str],
    cwd: Optional[Path] = None,
    timeout: int = 30,
) -> subprocess.CompletedProcess:
    """Выполнить subprocess.run без exception. Возвращает CompletedProcess."""
    return subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        timeout=timeout,
        encoding="utf-8",
        errors="replace",
    )


def _which(binary: str) -> bool:
    return shutil.which(binary) is not None


# ── публичный API ────────────────────────────────────────────────────────


def ensure_gh_ready() -> dict:
    """Проверить что установлены ``gh`` и ``git`` и gh авторизован.

    Возвращает ``{"ok": True}`` при успехе, иначе ``{"ok": False, "detail": str}``.
    """
    if not _which("git"):
        return {"ok": False, "detail": "git не найден в PATH"}
    if not _which("gh"):
        return {
            "ok": False,
            "detail": (
                "GitHub CLI не найден. Установи: `winget install GitHub.cli`, "
                "потом `gh auth login`."
            ),
        }
    r = _run(["gh", "auth", "status"], timeout=10)
    if r.returncode != 0:
        return {
            "ok": False,
            "detail": f"gh не авторизован. Выполни `gh auth login`. ({r.stderr.strip()[:200]})",
        }
    return {"ok": True}


def ensure_gitignore(path: Path) -> None:
    """Создаёт ``.gitignore`` если его ещё нет. Базовый набор для Python-проектов."""
    gi = path / ".gitignore"
    if gi.exists():
        return
    gi.write_text(
        "__pycache__/\n"
        "*.py[cod]\n"
        "*$py.class\n"
        "*.so\n"
        ".venv/\n"
        "venv/\n"
        "env/\n"
        ".env\n"
        ".idea/\n"
        ".vscode/\n"
        "*.log\n"
        ".helm/\n"
        ".DS_Store\n"
        "Thumbs.db\n",
        encoding="utf-8",
    )


def git_init(path: Path) -> dict:
    """Инициализировать git-репо если ``.git`` ещё нет. Главная ветка — ``main``."""
    if (path / ".git").exists():
        return {"ok": True, "detail": "already a repo"}
    r = _run(["git", "init", "-b", "main"], cwd=path)
    if r.returncode != 0:
        # Старый git без флага -b — fallback на init + checkout
        r = _run(["git", "init"], cwd=path)
        if r.returncode != 0:
            return {"ok": False, "detail": r.stderr.strip()[:300]}
        _run(["git", "checkout", "-b", "main"], cwd=path)
    return {"ok": True, "detail": "initialized"}


def get_remote_url(path: Path) -> str:
    """Вернуть remote origin URL или пустую строку."""
    r = _run(["git", "remote", "get-url", "origin"], cwd=path, timeout=5)
    if r.returncode != 0:
        return ""
    return r.stdout.strip()


def _remote_exists(path: Path) -> bool:
    return bool(get_remote_url(path))


def create_repo(
    path: Path,
    name: str,
    private: bool = True,
    description: str = "",
) -> dict:
    """Создать новый репо на GitHub через gh CLI + привязать origin.

    - Требует что path уже является git-репо (``git_init`` вызван заранее).
    - Если remote origin уже настроен — возвращает ok=True без действий.
    - По умолчанию private.
    """
    env_check = ensure_gh_ready()
    if not env_check["ok"]:
        return env_check
    if not (path / ".git").exists():
        return {"ok": False, "detail": "в папке нет .git — сначала вызови git_init"}
    if _remote_exists(path):
        return {"ok": True, "detail": "remote уже настроен", "repo_url": get_remote_url(path)}

    args = [
        "gh", "repo", "create", name,
        "--private" if private else "--public",
        "--source", str(path),
        "--remote", "origin",
    ]
    if description:
        args.extend(["--description", description])

    r = _run(args, cwd=path, timeout=60)
    if r.returncode != 0:
        return {"ok": False, "detail": (r.stderr or r.stdout).strip()[:400]}

    url = get_remote_url(path)
    return {"ok": True, "detail": "created", "repo_url": url}


def link_existing_repo(path: Path, repo_full_name: str) -> dict:
    """Связать существующий локальный репо с уже созданным на GitHub.

    repo_full_name в формате ``owner/repo`` (например ``octocat/hello-world``).
    Используется когда пользователь уже создал пустой репо вручную.
    """
    if not (path / ".git").exists():
        ginit = git_init(path)
        if not ginit["ok"]:
            return ginit

    remote = f"https://github.com/{repo_full_name}.git"
    if _remote_exists(path):
        cur = get_remote_url(path)
        if cur == remote or cur.rstrip("/").endswith(repo_full_name + ".git") or cur.rstrip("/").endswith(repo_full_name):
            return {"ok": True, "detail": "already linked", "repo_url": cur}
        return {
            "ok": False,
            "detail": f"origin уже указывает на {cur}, не трогаю. Удали вручную если нужно.",
        }

    r = _run(["git", "remote", "add", "origin", remote], cwd=path)
    if r.returncode != 0:
        return {"ok": False, "detail": r.stderr.strip()[:300]}
    return {"ok": True, "detail": "linked", "repo_url": remote}


def commit_all(path: Path, message: str) -> dict:
    """``git add -A && git commit -m "..."``. Безопасен: если нечего коммитить — ok=True."""
    add = _run(["git", "add", "-A"], cwd=path)
    if add.returncode != 0:
        return {"ok": False, "detail": add.stderr.strip()[:300]}

    # Проверяем есть ли что коммитить
    status = _run(["git", "status", "--porcelain"], cwd=path, timeout=10)
    if not status.stdout.strip():
        return {"ok": True, "detail": "nothing to commit", "sha": ""}

    cm = _run(["git", "commit", "-m", message], cwd=path, timeout=30)
    if cm.returncode != 0:
        return {"ok": False, "detail": (cm.stderr or cm.stdout).strip()[:300]}

    sha = _run(["git", "rev-parse", "HEAD"], cwd=path, timeout=5).stdout.strip()
    return {"ok": True, "detail": "committed", "sha": sha}


def push(path: Path, set_upstream: bool = False) -> dict:
    """``git push`` (с ``-u origin main`` на первом пуше)."""
    args = ["git", "push"]
    if set_upstream:
        # Определяем текущую ветку
        br = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=path, timeout=5).stdout.strip()
        args = ["git", "push", "-u", "origin", br or "main"]
    r = _run(args, cwd=path, timeout=120)
    if r.returncode != 0:
        return {"ok": False, "detail": (r.stderr or r.stdout).strip()[:400]}
    return {"ok": True, "detail": "pushed"}


def head_sha(path: Path) -> str:
    r = _run(["git", "rev-parse", "HEAD"], cwd=path, timeout=5)
    return r.stdout.strip() if r.returncode == 0 else ""


def repo_web_url(path: Path) -> str:
    """Превратить ``git@github.com:X/Y.git`` или ``https://.../X/Y.git`` в ссылку вида ``https://github.com/X/Y``."""
    raw = get_remote_url(path)
    if not raw:
        return ""
    # ssh
    if raw.startswith("git@"):
        # git@github.com:owner/repo.git
        _, _, rest = raw.partition(":")
        rest = rest[:-4] if rest.endswith(".git") else rest
        return f"https://github.com/{rest}"
    # https
    url = raw[:-4] if raw.endswith(".git") else raw
    return url
