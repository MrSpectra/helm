"""Сборщик авто-саммари по завершённой задаче.

Цель: после каждой задачи пользователь должен в один клик увидеть *что
произошло* — без того чтобы лезть в лог Claude, открывать git-клиент или
спрашивать меня отдельно.

Источники данных:
  * Хвост ``log_path`` — последние 2-3 КБ output'а Claude CLI. Т.к. мы запускаем
    ``claude --print``, output это и есть финальный ответ ассистента.
  * ``git --name-only`` в рабочей папке (worktree или repo root) — список
    тронутых файлов за последний коммит или в staging.
  * Последний коммит (SHA + первая строка message) — если был сделан.

Формат итога: компактный markdown, <=1500 символов, кладём в ``tasks.summary``.

Важно: этот модуль не должен падать. Любая ошибка git/IO → пустые поля. Мы
никогда не хотим что бы сбор саммари уронил воркер.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Optional

# Маркеры начала output'а claude_runner (см. services/claude_runner.py header).
_OUTPUT_MARK = "--- output ---\n"

# Максимум хвоста лога, который мы читаем для извлечения текста ассистента.
_MAX_LOG_BYTES = 8000

# Шумовые строки, которые claude_runner сам подмешивает в лог — вырезаем.
_NOISE_PATTERNS = (
    re.compile(r"^\[helm\].*$", re.MULTILINE),
    re.compile(r"^=== helm:.*$", re.MULTILINE),
)


def _read_tail(path: str, n_bytes: int = _MAX_LOG_BYTES) -> str:
    """Вернуть хвост файла декодированный в utf-8 (errors=replace)."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > n_bytes:
                f.seek(size - n_bytes)
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def extract_assistant_tail(log_path: str, max_chars: int = 1200) -> str:
    """Взять финальный кусок output Claude из лога, почистить шум.

    Возвращает текст длиной <= ``max_chars``; приклеивает ``…`` если обрезали.
    Пустая строка — если лог недоступен или пустой.
    """
    raw = _read_tail(log_path)
    if not raw:
        return ""
    # Отрезать всё до маркера "--- output ---" (если он есть в видимом хвосте).
    idx = raw.find(_OUTPUT_MARK)
    if idx != -1:
        raw = raw[idx + len(_OUTPUT_MARK):]
    # Убрать [helm] подсказки / технические заголовки.
    for pat in _NOISE_PATTERNS:
        raw = pat.sub("", raw)
    text = raw.strip()
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    # Обрезаем с начала, т.к. финал важнее. Ставим многоточие.
    return "…" + text[-(max_chars - 1):]


# ─── Git helpers ─────────────────────────────────────────────────────────
def _git(cwd: str, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", cwd, *args],
        capture_output=True,
        text=True,
        check=False,  # мы сами проверяем returncode
    )


def _is_git_repo(path: str) -> bool:
    if not path or not Path(path).is_dir():
        return False
    r = _git(path, "rev-parse", "--is-inside-work-tree")
    return r.returncode == 0 and r.stdout.strip() == "true"


def git_changes(wt_path: Optional[str], base_branch: str = "main") -> dict:
    """Собрать информацию об изменениях в рабочей папке task-worktree.

    Возвращает dict:
      * ``files`` — список имён файлов (от корня репо). max 50.
      * ``added``, ``modified``, ``deleted`` — счётчики по статусу.
      * ``commit_sha`` — первая строка HEAD (short SHA), если есть.
      * ``commit_msg`` — first line of HEAD commit message.

    Работает с двумя стратегиями (по очереди, пока какая-то не даст результат):
      1. ``git log base_branch..HEAD --name-status`` — что было закоммичено в
         ветке задачи относительно main. Идеально для worktree-сценария.
      2. ``git diff --name-status HEAD`` + ``git status --porcelain`` — для
         случая когда коммита нет (non-git проект падает на ``_is_git_repo``).

    Любая ошибка → пустой dict-заглушка.
    """
    empty = {
        "files": [],
        "added": 0,
        "modified": 0,
        "deleted": 0,
        "commit_sha": "",
        "commit_msg": "",
    }
    if not wt_path or not _is_git_repo(wt_path):
        return empty

    files: list[str] = []
    added = modified = deleted = 0
    commit_sha = ""
    commit_msg = ""

    # Стратегия 1: diff между base_branch и HEAD (ветка задачи).
    head = _git(wt_path, "rev-parse", "HEAD")
    head_sha = head.stdout.strip() if head.returncode == 0 else ""
    if head_sha:
        commit_sha = head_sha[:10]
        msg = _git(wt_path, "log", "-1", "--pretty=%s", "HEAD")
        if msg.returncode == 0:
            commit_msg = msg.stdout.strip()[:200]

    # Попробуем diff ветка-задачи vs base_branch.
    if base_branch:
        r = _git(wt_path, "diff", "--name-status", f"{base_branch}...HEAD")
        if r.returncode == 0 and r.stdout.strip():
            for line in r.stdout.strip().splitlines():
                parts = line.split("\t")
                if len(parts) < 2:
                    continue
                status = parts[0].strip()
                fname = parts[-1].strip()
                files.append(fname)
                if status.startswith("A"):
                    added += 1
                elif status.startswith("D"):
                    deleted += 1
                else:
                    modified += 1

    # Стратегия 2: staging/working tree (если в ветке коммитов нет).
    if not files:
        r = _git(wt_path, "status", "--porcelain")
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                if len(line) < 3:
                    continue
                code = line[:2]
                fname = line[3:].strip().split(" -> ")[-1]
                files.append(fname)
                if code.startswith(("A", "?")):
                    added += 1
                elif code.startswith("D"):
                    deleted += 1
                else:
                    modified += 1

    # Обрезаем список файлов (в UI всё равно покажем top-N).
    files = files[:50]

    return {
        "files": files,
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "commit_sha": commit_sha,
        "commit_msg": commit_msg,
    }


# ─── Compose final summary ───────────────────────────────────────────────
def _format_file_list(files: list[str], max_items: int = 10) -> str:
    if not files:
        return "(изменений в файлах не видно)"
    shown = files[:max_items]
    extra = len(files) - len(shown)
    bullets = "\n".join(f"- `{f}`" for f in shown)
    if extra > 0:
        bullets += f"\n- …и ещё {extra} файл(ов)"
    return bullets


def build_summary(
    *,
    status: str,
    task: dict,
    project: dict,
    log_path: Optional[str],
    wt_path: Optional[str],
    base_branch: str = "main",
    merge_status: Optional[str] = None,
    error: Optional[str] = None,
) -> dict:
    """Собрать summary-пакет для UPDATE в tasks.

    Возвращает dict с ключами, которые ложатся напрямую в колонки БД:
      * ``summary`` — короткий markdown
      * ``changed_files`` — JSON строка (array)
      * ``commit_sha`` — first 10 chars HEAD SHA (или '')
      * ``commit_msg`` — first line HEAD message (или '')
    """
    assistant_tail = extract_assistant_tail(log_path) if log_path else ""
    changes = git_changes(wt_path, base_branch=base_branch)

    # Компонуем читаемый markdown.
    status_icon = {
        "done": "✓",
        "failed": "✗",
    }.get(status, "•")

    lines: list[str] = []
    lines.append(f"## {status_icon} {status.upper()}")
    if merge_status and merge_status not in ("merged", "no_vcs", None):
        lines.append(f"_merge: {merge_status}_")
    if error:
        # error может быть длинным — ужмём
        err_short = error.strip().splitlines()[0][:200]
        lines.append(f"**Ошибка:** {err_short}")

    # Краткая сводка по файлам.
    stats_bits: list[str] = []
    if changes["added"]:
        stats_bits.append(f"+{changes['added']} added")
    if changes["modified"]:
        stats_bits.append(f"~{changes['modified']} modified")
    if changes["deleted"]:
        stats_bits.append(f"-{changes['deleted']} deleted")
    if stats_bits:
        lines.append("**Файлы:** " + ", ".join(stats_bits))
    lines.append(_format_file_list(changes["files"]))

    # Информация о коммите.
    if changes["commit_sha"]:
        msg = changes["commit_msg"] or "(без сообщения)"
        lines.append(f"**Коммит:** `{changes['commit_sha']}` — {msg}")

    # Финальный ответ Claude (если есть).
    if assistant_tail:
        lines.append("\n**Что сказал Claude:**")
        lines.append("```")
        lines.append(assistant_tail)
        lines.append("```")

    summary_md = "\n\n".join(lines)
    # Хард-лимит на случай если assistant_tail всё ещё длинный.
    if len(summary_md) > 3500:
        summary_md = summary_md[:3500] + "\n…(обрезано)"

    return {
        "summary": summary_md,
        "changed_files": json.dumps(changes["files"], ensure_ascii=False),
        "commit_sha": changes["commit_sha"] or "",
        "commit_msg": changes["commit_msg"] or "",
    }
