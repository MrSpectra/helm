"""/edits - ручные правки в существующий проект через Claude CLI.

Быстрый путь для правок от тестера: открываешь модалку «Правки»,
указываешь название проекта (или путь), вставляешь описание правки,
по желанию закидываешь файлы (скриншоты/тексты/логи) - и Helm
поднимает Claude CLI в нужной папке и отдаёт ему всё это как контекст.

Endpoints:
  POST   /edits/run             (multipart/form-data) - запустить правку
                                  fields: project, prompt, files[]
                                  returns: {job_id, project_path, log_path}
  GET    /edits/{job_id}        - статус + хвост лога
  GET    /edits                 - список последних job'ов (в памяти)

Поиск проекта:
    1) Точное совпадение имени в БД ``projects``
    2) LIKE-совпадение в БД
    3) Fuzzy-поиск по подпапкам ~/Desktop (и настраиваемых baseDirs)
    4) Абсолютный путь, если пользователь его указал

Все job'ы живут в памяти процесса - история после рестарта не сохраняется
(лог-файлы остаются на диске в ``~/.helm/edits/<job_id>/``).
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException

from helm_core.config import DATA_DIR
from helm_core.db import db, get_setting, set_setting
from helm_core.events import log_event
from helm_core.services import claude_runner

router = APIRouter(tags=["edits"])

# ── Runtime state ─────────────────────────────────────────────────────────
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = asyncio.Lock()
_EDITS_DIR: Path = DATA_DIR / "edits"
_EDITS_DIR.mkdir(parents=True, exist_ok=True)

# Максимальный размер одного файла (10 MB) и суммарный на правку (40 MB).
_MAX_FILE_BYTES = 10 * 1024 * 1024
_MAX_TOTAL_BYTES = 40 * 1024 * 1024
_EDIT_TIMEOUT_SEC = float(os.environ.get("HELM_EDIT_TIMEOUT", "1800"))  # 30 мин


# ── Helpers ───────────────────────────────────────────────────────────────
def _safe_filename(name: str) -> str:
    name = (name or "").strip().replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^A-Za-z0-9._\- а-яА-ЯёЁ]", "_", name)
    return name[:200] or f"file-{int(time.time())}"


def _desktop_roots() -> list[Path]:
    """Куда ходим искать проекты по названию (если нет в БД)."""
    roots: list[Path] = []
    home = Path.home()
    for sub in ("Desktop", "Рабочий стол", "OneDrive/Desktop"):
        p = home / sub
        if p.exists():
            roots.append(p)
    # пользовательский список через setting
    extra = (get_setting("projects_base_dir") or "").strip()
    if extra:
        p = Path(extra)
        if p.exists() and p not in roots:
            roots.append(p)
    return roots


def _fuzzy_score(query: str, candidate: str) -> float:
    """Простой скоринг: exact > startswith > contains > нормализованный contains."""
    q = query.lower().strip()
    c = candidate.lower().strip()
    if not q or not c:
        return 0.0
    if q == c:
        return 1.0
    if c.startswith(q):
        return 0.85
    if q in c:
        return 0.7
    # нормализация - убираем пробелы/дефисы/подчёркивания
    def norm(s: str) -> str:
        return re.sub(r"[\s_\-]+", "", s)
    qn, cn = norm(q), norm(c)
    if qn and qn in cn:
        return 0.55
    # по пересечению символов (грубо)
    if qn and cn:
        common = sum(1 for ch in set(qn) if ch in cn)
        return common / max(len(qn), 1) * 0.4
    return 0.0


def _resolve_project(query: str) -> tuple[Optional[str], Optional[int], list[dict]]:
    """Возвращает (path, project_id_or_None, candidates[])."""
    query = (query or "").strip()
    if not query:
        return None, None, []

    # 1) Абсолютный путь
    try:
        p = Path(query)
        if p.is_absolute() and p.exists() and p.is_dir():
            return str(p), None, []
    except OSError:
        pass

    # 2) БД проектов
    candidates: list[dict] = []
    try:
        with db() as conn:
            rows = conn.execute(
                "SELECT id, name, path FROM projects WHERE deleted_at IS NULL"
            ).fetchall()
        for r in rows:
            score = _fuzzy_score(query, r["name"])
            if score > 0:
                candidates.append({
                    "source": "db", "id": r["id"],
                    "name": r["name"], "path": r["path"], "score": score,
                })
    except Exception:  # noqa: BLE001
        pass

    # 3) Папки на Desktop
    for root in _desktop_roots():
        try:
            for entry in root.iterdir():
                if not entry.is_dir():
                    continue
                score = _fuzzy_score(query, entry.name)
                if score > 0:
                    candidates.append({
                        "source": "fs", "id": None,
                        "name": entry.name, "path": str(entry), "score": score,
                    })
        except OSError:
            continue

    candidates.sort(key=lambda c: c["score"], reverse=True)

    # Лучший кандидат, если score достаточно уверенный
    best = candidates[0] if candidates else None
    if best and best["score"] >= 0.55:
        return best["path"], best.get("id"), candidates[:8]

    return None, None, candidates[:8]


def _build_prompt(user_prompt: str, files_dir: Path, file_names: list[str]) -> str:
    header = (
        "Ты работаешь в существующем проекте пользователя (cwd). "
        "Пользователь (его тестер) прислал правку. "
        "Разберись и внеси изменения аккуратно, не ломая существующий код. "
        "Если что-то непонятно - сначала прочитай README/CLAUDE.md/исходники, "
        "потом делай правки. После правок кратко отчитайся что именно изменил.\n\n"
    )
    if file_names:
        rel = files_dir.as_posix()
        header += (
            f"Вложения лежат в `{rel}` (относительно корня проекта): "
            + ", ".join(file_names) + ". "
            "Посмотри их перед тем как что-то менять (скриншоты - это контекст "
            "от тестера, текстовые файлы - описания или логи).\n\n"
        )
    header += "=== ПРАВКА ОТ ТЕСТЕРА ===\n"
    return header + (user_prompt or "").strip() + "\n"


async def _run_job(job_id: str) -> None:
    """Фоновый воркер одной правки."""
    job = _JOBS.get(job_id)
    if not job:
        return
    job["status"] = "running"
    job["started_at"] = time.time()
    try:
        result = await claude_runner.run(
            prompt=job["prompt"],
            cwd=job["project_path"],
            log_path=job["log_path"],
            timeout_sec=_EDIT_TIMEOUT_SEC,
        )
        job["exit_code"] = result.exit_code
        job["timed_out"] = result.timed_out
        job["rate_limited"] = result.rate_limited
        job["cost_usd"] = result.cost_usd
        job["input_tokens"] = result.input_tokens
        job["output_tokens"] = result.output_tokens
        if result.timed_out:
            job["status"] = "timeout"
        elif result.rate_limited:
            job["status"] = "rate_limited"
        elif result.exit_code == 0:
            job["status"] = "done"
        else:
            job["status"] = "failed"
    except Exception as e:  # noqa: BLE001
        job["status"] = "failed"
        job["error"] = str(e)[:500]
        try:
            with open(job["log_path"], "a", encoding="utf-8") as f:
                f.write(f"\n[helm] edits job crashed: {e}\n")
        except OSError:
            pass
    finally:
        job["ended_at"] = time.time()
        try:
            await log_event(
                job.get("project_id"), None, "edits.finished",
                {"job_id": job_id, "status": job["status"],
                 "exit_code": job.get("exit_code")},
            )
        except Exception:  # noqa: BLE001
            pass


def _tail(path: str, n_bytes: int = 8000) -> str:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > n_bytes:
                f.seek(size - n_bytes)
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


# ── Не-multipart роуты регистрируются всегда ──────────────────────────────
@router.get("/edits")
def list_jobs(limit: int = 30) -> dict:
    items = sorted(_JOBS.values(), key=lambda j: j.get("created_at", 0), reverse=True)
    return {"items": [_job_view(j) for j in items[:limit]]}


@router.get("/edits/{job_id}")
def get_job(job_id: str) -> dict:
    job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    return _job_view(job, include_log=True)


@router.post("/edits/resolve")
async def resolve(body: dict) -> dict:
    """Позволяет фронту заранее проверить куда попадёт правка."""
    query = (body or {}).get("project", "") if isinstance(body, dict) else ""
    path, pid, candidates = _resolve_project(query)
    return {"path": path, "project_id": pid, "candidates": candidates}


def _job_view(job: dict, include_log: bool = False) -> dict:
    view = {
        "job_id": job["job_id"],
        "status": job.get("status", "pending"),
        "project": job.get("project_query"),
        "project_path": job.get("project_path"),
        "project_id": job.get("project_id"),
        "created_at": job.get("created_at"),
        "started_at": job.get("started_at"),
        "ended_at": job.get("ended_at"),
        "exit_code": job.get("exit_code"),
        "timed_out": job.get("timed_out", False),
        "rate_limited": job.get("rate_limited", False),
        "cost_usd": job.get("cost_usd", 0.0),
        "input_tokens": job.get("input_tokens", 0),
        "output_tokens": job.get("output_tokens", 0),
        "error": job.get("error"),
        "files": job.get("files", []),
    }
    if include_log:
        view["log"] = _tail(job["log_path"])
    return view
# ── Claude model resolution (Sonnet / Opus / Default) ─────────────────────
# The user picks a default model via the Helm dropdown for all claude
# launches (Claude CLI + Claude Agents). Stored in settings.claude_default_model.
# Значения: '' (default), 'sonnet', 'opus', 'haiku', или полный model id
# (claude-sonnet-4-6, claude-opus-4-7).
def _resolve_claude_model(requested: str | None) -> str:
    """Вернуть имя модели для передачи в ``claude --model X``.

    Приоритет: явно запрошенная (body.model) > setting claude_default_model.
    Возвращает '' если default (без --model флага).
    """
    if requested is not None:
        val = str(requested).strip().lower()
        if val == "default":
            return ""
        if val:
            return val
    try:
        stored = (get_setting("claude_default_model") or "").strip().lower()
    except Exception:  # noqa: BLE001
        stored = ""
    if stored and stored != "default":
        return stored
    return ""


def _model_flag(model: str) -> str:
    """Собрать ``--model X`` фрагмент или '' если default. Простая sanitize."""
    m = (model or "").strip()
    if not m:
        return ""
    if not re.match(r"^[A-Za-z0-9_.\-]+$", m):
        return ""
    return f"--model {m}"


# ── Интерактивный запуск (через services.terminal_launcher) ───────────────
# Логика UTF-8 + wt.exe + fallback вынесена в services/terminal_launcher.py.
# Здесь - только сборка command_line из claude_bin + initial_prompt.
def _launch_interactive(
    project_path: str, initial_prompt: str = "", model: str = "", mode: str = ""
) -> dict:
    """Открыть отдельное окно терминала с ``claude --dangerously-skip-permissions``
    в папке ``project_path``. Если задан ``initial_prompt`` - он передаётся
    Claude'у первым аргументом. Если задан ``model`` - флаг ``--model X``.

    ``mode``:
      - ``"ultra"``  - ultracode: xhigh effort (``set CLAUDE_CODE_EFFORT_LEVEL=xhigh``)
                       + стартовая команда ``/effort ultracode``
      - ``"auto"``   - адаптивный effort (``set CLAUDE_CODE_EFFORT_LEVEL=auto``)
      - ``""``       - как есть (дефолт из глобального settings)
    """
    from helm_core.services.terminal_launcher import launch_terminal

    claude_bin = os.environ.get(
        "HELM_CLAUDE", os.environ.get("HELM_P_CLAUDE", "claude")
    )
    parts = [claude_bin]
    mf = _model_flag(model)
    if mf:
        parts.append(mf)
    parts.append("--dangerously-skip-permissions")
    prefix = " ".join(parts)
    # ultra без своего prompt - подаём /effort ultracode стартовой командой.
    # КРИТИЧНО: для ultra НЕ задаём CLAUDE_CODE_EFFORT_LEVEL вообще. Любое
    # значение этой env (даже xhigh) блокирует ultracode: команда отвечает
    # "CLAUDE_CODE_EFFORT_LEVEL=X overrides effort - clear it and ultracode
    # takes over". Глобальный ~/.claude/settings.json эту env тоже НЕ задаёт
    # (убрана), иначе она перебила бы любой наш set из cmd.
    if mode == "ultra" and not initial_prompt:
        initial_prompt = "/effort ultracode"
    if initial_prompt:
        safe = initial_prompt.replace('"', '\\"')
        cmd_line = f'{prefix} "{safe}"'
    else:
        cmd_line = prefix
    if mode == "auto":
        # env больше не задана в глобальном settings - этот set реально вступает
        # в силу (раньше settings.json=auto перебивал его, set был холостым)
        cmd_line = f"set CLAUDE_CODE_EFFORT_LEVEL=auto && {cmd_line}"

    return launch_terminal(
        project_path=project_path,
        command_line=cmd_line,
        title=f"Helm :: {Path(project_path).name}",
        keep_open=True,
    )


def _launch_agents_dashboard(project_path: str, model: str = "") -> dict:
    """Открыть отдельное окно терминала с ``claude agents`` (Claude Code 2.1.139+)
    в папке ``project_path``. Дашборд всех Claude-сессий с переключением.
    Если задан ``model`` - флаг ``--model X`` идёт до подкоманды ``agents``.
    """
    from helm_core.services.terminal_launcher import launch_terminal

    claude_bin = os.environ.get(
        "HELM_CLAUDE", os.environ.get("HELM_P_CLAUDE", "claude")
    )
    mf = _model_flag(model)
    cmd_line = f"{claude_bin} {mf} agents".replace("  ", " ").strip()

    return launch_terminal(
        project_path=project_path,
        command_line=cmd_line,
        title="Helm :: Claude Agents Dashboard",
        keep_open=True,
    )




@router.post("/edits/launch")
async def launch_interactive(body: dict) -> dict:
    """Открыть cmd-окно (Windows) или терминал (Linux/Mac) с claude в папке проекта.

    Body: {"project": "...", "prompt": "опционально - стартовое сообщение"}
    """
    body = body or {}
    project_q = str(body.get("project", "")).strip()
    initial_prompt = str(body.get("prompt", "")).strip()
    model = _resolve_claude_model(body.get("model"))
    if not project_q:
        raise HTTPException(400, "project is empty")

    path, pid, candidates = _resolve_project(project_q)
    if not path:
        raise HTTPException(
            404,
            {"detail": "не нашёл проект", "query": project_q, "candidates": candidates},
        )

    try:
        info = await asyncio.to_thread(_launch_interactive, path, initial_prompt, model)
    except Exception as e:  # noqa: BLE001
        await log_event(pid, None, "edits.launch_failed",
                        {"project": project_q, "error": str(e)[:500]})
        raise HTTPException(500, f"не удалось запустить: {e}")

    await log_event(pid, None, "edits.launched",
                    {"project": project_q, "path": path, "method": info.get("method")})
    return {"ok": True, "project_path": path, "project_id": pid, **info}


# ── Свободный запуск - Claude CLI в отдельном окне без привязки к проекту ──
def _free_launch_dir() -> str:
    """Куда `cd` делать если проект не указан.

    Приоритет:
      1. env HELM_CLAUDE_FREE_DIR (если указан и существует)
      2. setting 'claude_free_dir' из БД (если указан и существует)
      3. ~/Desktop  (или 'Рабочий стол' если такая папка есть)
      4. ~         (как последний фолбэк)
    """
    env_dir = (os.environ.get("HELM_CLAUDE_FREE_DIR") or "").strip()
    if env_dir:
        p = Path(env_dir)
        if p.exists() and p.is_dir():
            return str(p)
    try:
        setting_dir = (get_setting("claude_free_dir") or "").strip()
    except Exception:  # noqa: BLE001
        setting_dir = ""
    if setting_dir:
        p = Path(setting_dir)
        if p.exists() and p.is_dir():
            return str(p)
    home = Path.home()
    for sub in ("Desktop", "Рабочий стол", "OneDrive/Desktop"):
        p = home / sub
        if p.exists():
            return str(p)
    return str(home)


@router.post("/edits/launch-free")
async def launch_free(body: dict | None = None) -> dict:
    """Открыть отдельный терминал с ``claude --dangerously-skip-permissions``
    БЕЗ привязки к проекту.

    Body (опционально): {"path": "куда cd, иначе дефолт", "prompt": "стартовое сообщение"}
    """
    body = body or {}
    requested_path = str(body.get("path", "")).strip()
    initial_prompt = str(body.get("prompt", "")).strip()
    model = _resolve_claude_model(body.get("model"))
    mode = str(body.get("mode", "")).strip().lower()
    if mode not in ("", "auto", "ultra"):
        mode = ""

    if requested_path:
        p = Path(requested_path)
        if not (p.exists() and p.is_dir()):
            raise HTTPException(400, f"путь не существует или не папка: {requested_path}")
        path = str(p)
    else:
        path = _free_launch_dir()

    try:
        info = await asyncio.to_thread(_launch_interactive, path, initial_prompt, model, mode)
    except Exception as e:  # noqa: BLE001
        await log_event(None, None, "edits.launch_free_failed",
                        {"path": path, "error": str(e)[:500]})
        raise HTTPException(500, f"не удалось запустить: {e}")

    await log_event(None, None, "edits.launch_free",
                    {"path": path, "mode": mode, "method": info.get("method")})
    return {"ok": True, "path": path, "mode": mode, **info}


@router.post("/edits/launch-agents")
async def launch_agents(body: dict | None = None) -> dict:
    """Открыть отдельное окно с ``claude agents`` - дашбордом Claude-сессий.

    Body (опционально): {"path": "куда cd, иначе дефолт"}
    """
    body = body or {}
    requested_path = str(body.get("path", "")).strip()
    model = _resolve_claude_model(body.get("model"))

    if requested_path:
        p = Path(requested_path)
        if not (p.exists() and p.is_dir()):
            raise HTTPException(400, f"путь не существует или не папка: {requested_path}")
        path = str(p)
    else:
        path = _free_launch_dir()

    try:
        info = await asyncio.to_thread(_launch_agents_dashboard, path, model)
    except Exception as e:  # noqa: BLE001
        await log_event(None, None, "edits.launch_agents_failed",
                        {"path": path, "error": str(e)[:500]})
        raise HTTPException(500, f"не удалось запустить claude agents: {e}")

    await log_event(None, None, "edits.launch_agents",
                    {"path": path, "method": info.get("method")})
    return {"ok": True, "path": path, **info}


# ── Claude default model setting (Helm dropdown ▾) ──────────────────
# Путь /edits/setting/... специально не /edits/claude-model чтобы не конфликтовать
# с GET /edits/{job_id} который перехватывает любой /edits/<string>.
@router.get("/edits/setting/claude-model")
async def get_claude_model() -> dict:
    """Текущая дефолтная модель для всех claude-запусков из Helm.

    Возвращает: {"model": "sonnet" | "opus" | "haiku" | "<id>" | "default"}.
    """
    try:
        val = (get_setting("claude_default_model") or "").strip().lower()
    except Exception:  # noqa: BLE001
        val = ""
    return {"model": val or "default"}


@router.post("/edits/setting/claude-model")
async def set_claude_model(body: dict | None = None) -> dict:
    """Сохранить дефолтную модель. Body: {"model": "sonnet"|"opus"|"haiku"|"default"|"<id>"}.

    "" или "default" - сбрасывает override (Claude использует свой дефолт).
    """
    body = body or {}
    requested = str(body.get("model", "")).strip().lower()
    if requested == "default":
        requested = ""
    if requested and not re.match(r"^[A-Za-z0-9_.\-]+$", requested):
        raise HTTPException(400, f"invalid model id: {body.get('model')}")
    try:
        set_setting("claude_default_model", requested)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"не удалось сохранить: {e}") from e
    await log_event(None, None, "edits.claude_model_set", {"model": requested or "default"})
    return {"ok": True, "model": requested or "default"}


# ── Multipart upload роут - только если установлен python-multipart ───────
_UPLOAD_ENABLED = False
try:
    import multipart  # noqa: F401
    _UPLOAD_ENABLED = True
except ImportError:
    try:
        import python_multipart  # noqa: F401
        _UPLOAD_ENABLED = True
    except ImportError:
        _UPLOAD_ENABLED = False


if _UPLOAD_ENABLED:
    from fastapi import File, Form, UploadFile  # type: ignore[import]

    @router.post("/edits/run")
    async def run_edit(
        project: str = Form(...),
        prompt: str = Form(...),
        files: list[UploadFile] = File(default=[]),
    ) -> dict:
        """Запустить правку. Возвращает job_id - статус тянем через GET /edits/{job_id}."""
        prompt = (prompt or "").strip()
        if not prompt:
            raise HTTPException(400, "prompt is empty")

        path, pid, candidates = _resolve_project(project)
        if not path:
            raise HTTPException(
                404,
                {
                    "detail": "не нашёл проект по названию",
                    "query": project,
                    "candidates": candidates,
                },
            )

        job_id = uuid.uuid4().hex[:12]
        job_dir = _EDITS_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        log_path = str(job_dir / "output.log")

        # Куда кладём приложенные файлы (относительно корня проекта)
        attachments_rel = Path(".helm_edits_inbox") / job_id
        attachments_abs = Path(path) / attachments_rel
        attachments_abs.mkdir(parents=True, exist_ok=True)

        saved_files: list[dict] = []
        total_bytes = 0
        for uf in files or []:
            if not uf or not uf.filename:
                continue
            safe = _safe_filename(uf.filename)
            dest = attachments_abs / safe
            # избегаем коллизий
            if dest.exists():
                stem, suf = dest.stem, dest.suffix
                dest = attachments_abs / f"{stem}-{int(time.time())}{suf}"

            size = 0
            try:
                with dest.open("wb") as out:
                    while True:
                        chunk = await uf.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        total_bytes += len(chunk)
                        if size > _MAX_FILE_BYTES:
                            out.close()
                            try:
                                dest.unlink()
                            except OSError:
                                pass
                            raise HTTPException(
                                413,
                                f"файл '{safe}' слишком большой (лимит {_MAX_FILE_BYTES // (1024 * 1024)} MB)",
                            )
                        if total_bytes > _MAX_TOTAL_BYTES:
                            out.close()
                            try:
                                dest.unlink()
                            except OSError:
                                pass
                            raise HTTPException(
                                413,
                                f"суммарно слишком много (лимит {_MAX_TOTAL_BYTES // (1024 * 1024)} MB)",
                            )
                        out.write(chunk)
            finally:
                try:
                    await uf.close()
                except Exception:  # noqa: BLE001
                    pass
            saved_files.append({"name": safe, "size": size})

        file_names = [f["name"] for f in saved_files]
        full_prompt = _build_prompt(prompt, attachments_rel, file_names)

        job = {
            "job_id": job_id,
            "status": "queued",
            "created_at": time.time(),
            "project_query": project,
            "project_path": path,
            "project_id": pid,
            "prompt": full_prompt,
            "prompt_user": prompt,
            "log_path": log_path,
            "files": saved_files,
            "attachments_rel": str(attachments_rel).replace("\\", "/"),
        }
        async with _JOBS_LOCK:
            _JOBS[job_id] = job

        await log_event(
            pid, None, "edits.started",
            {"job_id": job_id, "project": project, "path": path,
             "files": len(saved_files)},
        )

        asyncio.create_task(_run_job(job_id))
        return {
            "ok": True,
            "job_id": job_id,
            "project_path": path,
            "project_id": pid,
            "attachments": str(attachments_rel).replace("\\", "/"),
            "files": saved_files,
        }

    @router.delete("/edits/{job_id}")
    async def delete_job(job_id: str) -> dict:
        """Удалить запись job'a (папку с логом оставляем, чтобы можно было глянуть)."""
        job = _JOBS.pop(job_id, None)
        if not job:
            raise HTTPException(404, "job not found")
        return {"ok": True}


# Если multipart отсутствует - оставим заглушку, чтобы фронт получал понятную ошибку.
if not _UPLOAD_ENABLED:
    @router.post("/edits/run")
    async def run_edit_disabled() -> dict:  # type: ignore[no-redef]
        raise HTTPException(
            503,
            "python-multipart не установлен - поставь `pip install python-multipart` и перезапусти",
        )
