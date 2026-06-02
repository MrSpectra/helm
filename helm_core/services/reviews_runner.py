"""Reviews runner: запускает Claude CLI на одной правке (review).

Концепция:
  Пользователь создал правку (project_reviews row). Когда он жмёт
  «🤖 Поручить Claude» — мы поднимаем headless Claude CLI в папке
  проекта, отдаём ему текст правки + контекст, ждём результата,
  снимаем git diff и сохраняем в БД. Дальше юзер решает: применить
  (commit) / откатить / запросить изменения.

Ничего не комитится автоматически — всегда нужен ручной apply.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
import uuid
from pathlib import Path
from typing import Optional

from helm_core.config import DATA_DIR
from helm_core.db import db
from helm_core.events import log_event
from helm_core.services import claude_runner

# Папка под логи review-прогонов. Изолировано от /edits.
_REVIEWS_DIR: Path = Path(DATA_DIR) / "reviews"
try:
    _REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
except Exception:  # noqa: BLE001
    pass

# Дефолтный таймаут на одну правку — 30 минут.
_REVIEW_TIMEOUT_SEC = float(os.environ.get("HELM_REVIEW_TIMEOUT", "1800"))

# In-memory ссылки на работающие task'и — чтобы можно было отменить.
_RUNNING_JOBS: dict[int, asyncio.Task] = {}


# ── Helpers ───────────────────────────────────────────────────────────────


def _now() -> float:
    return time.time()


def _safe_git(args: list[str], cwd: Path, timeout: int = 10) -> tuple[int, str, str]:
    """git wrapper, возвращает (rc, stdout, stderr)."""
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return out.returncode, out.stdout or "", out.stderr or ""
    except FileNotFoundError:
        return 127, "", "git CLI не найден"
    except subprocess.TimeoutExpired:
        return 124, "", "git timeout"
    except Exception as e:  # noqa: BLE001
        return 1, "", str(e)[:300]


def _capture_diff(project_path: Path) -> str:
    """git diff текущего состояния workdir vs HEAD (включая untracked).

    Если репозитория нет — просто возвращаем сводку изменённых файлов
    относительно времени запуска (best-effort).
    """
    if not project_path.exists():
        return "[reviews] папка проекта не существует"
    if not (project_path / ".git").exists():
        # not a git repo — попробуем хотя бы перечислить свежие файлы
        try:
            return _summarise_recent_files(project_path)
        except Exception:  # noqa: BLE001
            return "[reviews] не git-репозиторий, diff недоступен"

    rc_st, out_st, _ = _safe_git(["status", "--short"], project_path)
    rc_d, out_d, _ = _safe_git(["diff", "HEAD"], project_path)
    # untracked files contribute via `git diff --no-index` per file — но это дорого.
    # Используем `git ls-files --others --exclude-standard` для списка untracked
    # и склеиваем их содержимое короткими блоками.
    rc_u, out_u, _ = _safe_git(
        ["ls-files", "--others", "--exclude-standard"], project_path
    )
    parts: list[str] = []
    if out_st.strip():
        parts.append("=== git status ===\n" + out_st.strip() + "\n")
    if out_d.strip():
        parts.append("=== git diff HEAD ===\n" + out_d)
    if out_u.strip():
        parts.append("=== untracked files ===\n" + out_u.strip() + "\n")
        for fname in out_u.splitlines()[:20]:
            f = (project_path / fname.strip())
            try:
                if f.is_file() and f.stat().st_size < 50_000:
                    txt = f.read_text(encoding="utf-8", errors="replace")
                    parts.append(f"--- new file: {fname} ---\n{txt}\n")
            except Exception:  # noqa: BLE001
                pass
    return "\n".join(parts) if parts else "[reviews] нет изменений"


def _summarise_recent_files(project_path: Path, since_ts: float = 0.0) -> str:
    """Fallback для не-git проектов: список свежих файлов."""
    lines: list[str] = ["=== recent files (no git) ==="]
    cnt = 0
    for f in project_path.rglob("*"):
        if not f.is_file():
            continue
        try:
            mtime = f.stat().st_mtime
        except OSError:
            continue
        if mtime < since_ts:
            continue
        rel = f.relative_to(project_path).as_posix()
        # Скип лишнего
        if any(x in rel for x in (".git/", "node_modules/", ".venv/", "__pycache__/")):
            continue
        lines.append(f"M {rel}")
        cnt += 1
        if cnt > 100:
            lines.append("…(обрезано)")
            break
    return "\n".join(lines)


def _read_project_context(project_path: Path) -> str:
    """Короткое описание проекта для промпта: README + структура."""
    parts: list[str] = []
    for cand in ("README.md", "Readme.md", "readme.md", "VISION.md", "CLAUDE.md"):
        p = project_path / cand
        if p.exists() and p.is_file():
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")[:3000]
                parts.append(f"=== {cand} ===\n{txt}\n")
            except OSError:
                pass
            break  # хватит одного
    # Структура верхнего уровня
    try:
        entries = sorted(
            [e.name for e in project_path.iterdir() if not e.name.startswith(".")]
        )[:60]
        parts.append("=== top-level files ===\n" + "\n".join(entries))
    except OSError:
        pass
    return "\n".join(parts)


def _build_prompt(
    review_id: int,
    title: str,
    body: str,
    extra: str,
    project_path: Path,
) -> str:
    ctx = _read_project_context(project_path)
    header = (
        "Ты исполняешь правку, поданную пользователем через Helm "
        "(встроенная система ревью проектов).\n"
        "Твоя задача:\n"
        "  1. Аккуратно прочитать релевантные файлы проекта.\n"
        "  2. Внести минимальные изменения, реализующие правку.\n"
        "  3. Не запускать git commit — Helm сам спросит у пользователя "
        "хочет ли он применить твой diff.\n"
        "  4. После работы кратко отчитаться что именно ты поменял.\n\n"
        f"=== контекст проекта ===\n{ctx}\n\n"
        f"=== ПРАВКА #{review_id} ===\n"
    )
    title_line = f"Заголовок: {title}\n" if title else ""
    extra_line = f"\n=== дополнительное уточнение ===\n{extra}\n" if extra else ""
    return header + title_line + "\n" + (body or "").strip() + extra_line + "\n"


# ── Public API ────────────────────────────────────────────────────────────


def _get(review_id: int) -> Optional[dict]:
    with db() as conn:
        r = conn.execute(
            "SELECT pr.*, p.path AS project_path, p.name AS project_name "
            "FROM project_reviews pr "
            "LEFT JOIN projects p ON p.id = pr.project_id "
            "WHERE pr.id=?",
            (review_id,),
        ).fetchone()
        return dict(r) if r else None


def _update(review_id: int, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = _now()
    sets = ", ".join(f"{k}=?" for k in fields)
    args = list(fields.values()) + [review_id]
    with db() as conn:
        conn.execute(f"UPDATE project_reviews SET {sets} WHERE id=?", args)


async def _run_async(review_id: int, extra_instruction: str = "") -> None:
    """Фоновая корутина: один прогон Claude по правке."""
    review = _get(review_id)
    if not review:
        return
    project_path_raw = (review.get("project_path") or "").strip()
    if not project_path_raw:
        _update(review_id, status="failed",
                error="у проекта не указан путь — запустить Claude нельзя",
                ended_at=_now())
        return
    project_path = Path(project_path_raw)
    if not project_path.exists():
        _update(review_id, status="failed",
                error=f"папка проекта не существует: {project_path}",
                ended_at=_now())
        return

    # Подготовка лога
    job_id = str(uuid.uuid4())
    log_path = _REVIEWS_DIR / f"{review_id}-{job_id}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    prompt = _build_prompt(
        review_id=review_id,
        title=str(review.get("title") or ""),
        body=str(review.get("body") or ""),
        extra=extra_instruction,
        project_path=project_path,
    )

    _update(
        review_id,
        status="in_progress",
        claude_job_id=job_id,
        log_path=str(log_path),
        started_at=_now(),
        ended_at=None,
        diff=None,
        commit_sha=None,
        error=None,
    )

    await log_event(
        review.get("project_id"), None, "review.run_started",
        {"review_id": review_id, "job_id": job_id, "title": review.get("title")},
    )

    try:
        result = await claude_runner.run(
            prompt=prompt,
            cwd=str(project_path),
            log_path=str(log_path),
            timeout_sec=_REVIEW_TIMEOUT_SEC,
        )
    except Exception as e:  # noqa: BLE001
        _update(review_id, status="failed",
                error=f"runner crash: {e}"[:500],
                ended_at=_now())
        await log_event(review.get("project_id"), None, "review.run_failed",
                        {"review_id": review_id, "error": str(e)[:300]})
        return

    diff = await asyncio.to_thread(_capture_diff, project_path)
    if result.timed_out:
        new_status = "failed"
        err = f"таймаут после {int(_REVIEW_TIMEOUT_SEC)}s"
    elif result.rate_limited:
        new_status = "failed"
        err = "Claude уперся в rate-limit"
    elif result.exit_code != 0:
        new_status = "failed"
        err = f"claude exit_code={result.exit_code}"
    else:
        # Успех. Если diff пустой — значит правка не применилась (Claude
        # ничего не поменял). Это всё равно состояние «ждёт ревью», просто
        # пользователь увидит что diff пустой.
        new_status = "awaiting_review"
        err = None

    _update(
        review_id,
        status=new_status,
        diff=diff[:200_000],   # на всякий случай — лимит на 200KB
        error=err,
        cost_usd=float(result.cost_usd or 0.0),
        input_tokens=int(result.input_tokens or 0),
        output_tokens=int(result.output_tokens or 0),
        ended_at=_now(),
    )

    await log_event(
        review.get("project_id"), None, "review.run_finished",
        {"review_id": review_id, "status": new_status,
         "exit_code": result.exit_code,
         "diff_lines": len(diff.splitlines()),
         "cost_usd": float(result.cost_usd or 0.0)},
    )


def kick(review_id: int, extra_instruction: str = "") -> bool:
    """Запустить фоновую задачу. Возвращает False если уже запущена.

    Безопасно вызывается из async-контекста (через FastAPI handler) — берём
    running loop. Если running loop отсутствует — фолбэк на новый loop в
    отдельном потоке (полезно для тестов/синхронных вызовов).
    """
    if review_id in _RUNNING_JOBS and not _RUNNING_JOBS[review_id].done():
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # Нет работающего loop — поднимем новый в отдельном потоке.
        # Это редкий путь (обычно нас зовут из async-route).
        import threading
        def _spawn():
            asyncio.run(_run_async(review_id, extra_instruction))
        threading.Thread(target=_spawn, daemon=True, name=f"review-{review_id}").start()
        return True

    task = loop.create_task(_run_async(review_id, extra_instruction))
    _RUNNING_JOBS[review_id] = task

    def _cleanup(_t: asyncio.Task) -> None:
        _RUNNING_JOBS.pop(review_id, None)

    task.add_done_callback(_cleanup)
    return True


def is_running(review_id: int) -> bool:
    t = _RUNNING_JOBS.get(review_id)
    return bool(t and not t.done())


def cancel(review_id: int) -> bool:
    t = _RUNNING_JOBS.get(review_id)
    if not t or t.done():
        return False
    t.cancel()
    return True


def tail_log(review_id: int, n_bytes: int = 8000) -> str:
    """Прочитать хвост лога Claude по review."""
    review = _get(review_id)
    if not review:
        return ""
    p = (review.get("log_path") or "").strip()
    if not p or not Path(p).exists():
        return ""
    try:
        size = os.path.getsize(p)
        with open(p, "rb") as f:
            if size > n_bytes:
                f.seek(size - n_bytes)
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


# ── Apply / Reject через git ──────────────────────────────────────────────


def apply_review(review_id: int) -> dict:
    """git add -A && git commit. Сохраняет sha в БД."""
    review = _get(review_id)
    if not review:
        return {"ok": False, "error": "review not found"}
    project_path = Path((review.get("project_path") or "").strip() or ".")
    if not project_path.exists():
        return {"ok": False, "error": "папка проекта не существует"}
    if not (project_path / ".git").exists():
        return {"ok": False, "error": "не git-репозиторий — нечего коммитить"}

    # ничего не делаем если status != awaiting_review
    if review.get("status") not in ("awaiting_review", "failed"):
        return {
            "ok": False,
            "error": f"нельзя применить из статуса {review.get('status')!r}",
        }

    title = (review.get("title") or "").strip() or f"review #{review_id}"
    msg = f"review #{review_id}: {title}"[:500]

    rc1, _, err1 = _safe_git(["add", "-A"], project_path, timeout=20)
    if rc1 != 0:
        return {"ok": False, "error": f"git add failed: {err1}"}

    # Если нет stagged изменений — git commit вернёт ошибку. Проверяем.
    rc_check, out_check, _ = _safe_git(["diff", "--cached", "--name-only"], project_path)
    if rc_check == 0 and not out_check.strip():
        _update(review_id, status="applied",
                commit_sha="(no-op)",
                error="diff пустой — нечего коммитить",
                ended_at=_now())
        return {"ok": True, "commit_sha": "", "note": "пустой diff, коммит не создавался"}

    rc2, out2, err2 = _safe_git(
        ["commit", "-m", msg, "--no-verify"], project_path, timeout=30,
    )
    if rc2 != 0:
        return {"ok": False, "error": f"git commit failed: {err2 or out2}"}

    rc3, out3, _ = _safe_git(
        ["rev-parse", "--short", "HEAD"], project_path,
    )
    sha = out3.strip() if rc3 == 0 else ""

    _update(review_id, status="applied", commit_sha=sha, ended_at=_now())
    return {"ok": True, "commit_sha": sha, "message": msg}


def reject_review(review_id: int) -> dict:
    """git checkout -- . && git clean -fd. Откатывает все изменения."""
    review = _get(review_id)
    if not review:
        return {"ok": False, "error": "review not found"}
    project_path = Path((review.get("project_path") or "").strip() or ".")
    if not project_path.exists():
        return {"ok": False, "error": "папка проекта не существует"}
    if not (project_path / ".git").exists():
        # для не-git просто пометим как rejected
        _update(review_id, status="rejected", ended_at=_now())
        return {
            "ok": True,
            "note": "не git-репо: изменения не откачены физически, только статус",
        }

    if review.get("status") not in ("awaiting_review", "failed"):
        return {
            "ok": False,
            "error": f"нельзя откатить из статуса {review.get('status')!r}",
        }

    rc1, _, err1 = _safe_git(["checkout", "--", "."], project_path, timeout=20)
    if rc1 != 0:
        return {"ok": False, "error": f"git checkout failed: {err1}"}
    rc2, _, err2 = _safe_git(["clean", "-fd"], project_path, timeout=20)
    if rc2 != 0:
        return {"ok": False, "error": f"git clean failed: {err2}"}

    _update(review_id, status="rejected", ended_at=_now())
    return {"ok": True, "note": "workdir восстановлен до HEAD"}
