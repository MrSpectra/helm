"""Auto-Improve - Helm сам придумывает, что улучшить в проекте.

Идея:
  1. Helm запускает Claude CLI в папке проекта с промптом "проанализируй и
     предложи 10 улучшений, потом выбери топ 3-6".
  2. Результат парсится в список ``Improvement`` (title, desc, category, impact).
  3. В режиме ``controlled`` цикл встаёт на паузу ``awaiting_review`` - ждёт что
     пользователь одобрит/отклонит/отредактирует.
  4. В режиме ``auto`` - сразу конвертирует picked=1 в задачи проекта и
     запускает следующий цикл (если ``max_cycles`` не исчерпан).

``max_cycles``:
  * ``1``   - одноразово
  * ``N>1`` - N циклов подряд
  * ``-1``  - пока не упрётся в rate-limit

Все длинные операции (вызов claude) выполняются через ``asyncio.to_thread``
чтобы не блокировать event-loop FastAPI.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Optional

from helm_core import rate_limit as _rl
from helm_core.config import HELM_STORAGE  # noqa: F401  # side-effect: ensure config loaded
from helm_core.db import db
from helm_core.events import log_event
from helm_core.services import claude_runner


# ── Prompt ────────────────────────────────────────────────────────────────
PROMPT_TEMPLATE = """Ты - senior инженер-ревьюер. Тебе нужно проанализировать проект в текущей папке и предложить конкретные улучшения.

Контекст:
- Проект: {name}
- Цикл улучшений: #{cycle}
- Уже реализованные улучшения (НЕ повторяй): {prev_titles}
- Ранее отклонённые (НЕ предлагай снова): {rejected_titles}
{focus_section}
Шаги:
1. Прочитай README / главные файлы / структуру проекта (ls, cat ключевых файлов).
2. Оцени автоматизацию, UX/удобство, архитектуру, тесты, документацию.
3. Сгенерируй 10 конкретных идей улучшения - каждая в формате JSON-объекта:
   {{
     "title": "краткое название (до 80 символов)",
     "description": "конкретный план: что добавить/изменить, какие файлы затронуть (ОБЯЗАТЕЛЬНО укажи реальные пути из проекта)",
     "category": "automation|ux|refactor|test|docs|perf|security|other",
     "impact": 1..5,
     "effort": 1..5,
     "files": ["path/to/file1.py", "path/to/file2.js"],
     "acceptance": "что должно работать после применения - 1-3 проверяемых критерия"
   }}
4. Из этих 10 выбери 3-6 лучших - те у которых высокий impact/effort и которые реально ускорят проект или сделают его лучше для пользователя.

ТРЕБОВАНИЯ:
- Пути файлов обязаны существовать в проекте (проверь через ls/find).
- Если предлагаешь новый файл - укажи его будущий путь и опиши зачем.
- "acceptance" - конкретные проверяемые шаги, НЕ "сделано хорошо".

ФОРМАТ ВЫВОДА (строго, без лишнего текста):
```json
{{
  "all": [ ... 10 объектов ... ],
  "picked_ids": [0, 3, 5, 7]   // индексы (0-based) из all, 3-6 штук
}}
```

Не выдумывай несуществующие файлы. Если проект уже идеален - всё равно найди что улучшить (может быть dev experience, документация, тестовое покрытие, CI/CD)."""


CATS = {"automation", "ux", "refactor", "test", "docs", "perf", "security", "other"}

# ── Batch-API prompt (no filesystem tool use required) ────────────────────
# Unlike PROMPT_TEMPLATE, this version does NOT ask Claude to run ls/cat.
# Instead the project context is pre-read by project_context.read_project_context
# and injected as {project_context}.
PROMPT_TEMPLATE_BATCH = """Ты - senior инженер-ревьюер. Тебе нужно проанализировать проект и предложить конкретные улучшения.

Контекст проекта предоставлен ниже (структура файлов + содержимое ключевых файлов).

Мета-данные:
- Проект: {name}
- Цикл улучшений: #{cycle}
- Уже реализованные улучшения (НЕ повторяй): {prev_titles}
- Ранее отклонённые (НЕ предлагай снова): {rejected_titles}
{focus_section}
== СОДЕРЖИМОЕ ПРОЕКТА ==
{project_context}
== КОНЕЦ СОДЕРЖИМОГО ==

Задание:
1. Оцени структуру, зависимости, архитектуру, тесты, документацию и dev-experience.
2. Сгенерируй 10 конкретных идей улучшения - каждая в формате JSON-объекта:
   {{
     "title": "краткое название (до 80 символов)",
     "description": "конкретный план: что добавить/изменить, какие файлы затронуть (ОБЯЗАТЕЛЬНО укажи реальные пути из проекта)",
     "category": "automation|ux|refactor|test|docs|perf|security|other",
     "impact": 1..5,
     "effort": 1..5,
     "files": ["path/to/file1.py", "path/to/file2.js"],
     "acceptance": "что должно работать после применения - 1-3 проверяемых критерия"
   }}
3. Из этих 10 выбери 3-6 лучших - высокий impact/effort, реально ускоряющих проект.

ТРЕБОВАНИЯ:
- Пути файлов обязаны существовать в проекте (используй только файлы из структуры выше).
- Если предлагаешь новый файл - укажи его будущий путь и опиши зачем.
- "acceptance" - конкретные проверяемые шаги, НЕ "сделано хорошо".

ФОРМАТ ВЫВОДА (строго, без лишнего текста):
```json
{{
  "all": [ ... 10 объектов ... ],
  "picked_ids": [0, 3, 5, 7]   // индексы (0-based) из all, 3-6 штук
}}
```

Если проект уже идеален - всё равно найди что улучшить (dev experience, тесты, CI/CD)."""


def _build_focus_section(focus_hint: str, focus_categories: str) -> str:
    """Собрать блок контекста фокуса для промпта."""
    parts: list[str] = []
    if focus_hint.strip():
        parts.append(f"- Задание / акцент: {focus_hint.strip()}")
    if focus_categories.strip():
        cats = [c.strip() for c in focus_categories.split(",") if c.strip() in CATS]
        if cats:
            cats_str = ", ".join(cats)
            parts.append(
                f"- Приоритетные категории: {cats_str}\n"
                f"  (минимум 5-7 идей из 10 должны относиться к этим категориям)"
            )
    return ("\n".join(parts) + "\n") if parts else ""


def _extract_json_block(raw: str) -> Optional[dict]:
    """Вытащить первый JSON-блок из ответа Claude.

    Устойчив к markdown-обёрткам ``` ```json или просто JSON в середине текста.
    """
    if not raw:
        return None
    # 1) попытка ```json ... ```
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL | re.IGNORECASE)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    # 2) первый {...} баланс
    depth = 0
    start = -1
    for i, ch in enumerate(raw):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                chunk = raw[start:i + 1]
                try:
                    return json.loads(chunk)
                except Exception:
                    start = -1
    return None


def parse_suggestions(raw: str) -> dict:
    """Распарсить ответ Claude → dict со списком ``all`` и ``picked_indices``.

    На некорректный формат возвращает пустое но валидное ``{"all": [], "picked_indices": []}``.
    """
    data = _extract_json_block(raw) or {}
    alls = data.get("all") if isinstance(data.get("all"), list) else []
    picked = data.get("picked_ids") or data.get("picked") or []

    cleaned: list[dict] = []
    for it in alls:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        cat = str(it.get("category") or "other").lower()
        if cat not in CATS:
            cat = "other"
        try:
            impact = int(it.get("impact") or 3)
        except (TypeError, ValueError):
            impact = 3
        try:
            effort = int(it.get("effort") or 3)
        except (TypeError, ValueError):
            effort = 3
        impact = max(1, min(5, impact))
        effort = max(1, min(5, effort))

        # files: список строк (необязательный)
        files_raw = it.get("files") or []
        files: list[str] = []
        if isinstance(files_raw, list):
            for f in files_raw:
                if isinstance(f, str) and f.strip():
                    files.append(f.strip()[:200])
        files = files[:12]  # ограничим чтобы не раздувать

        acceptance = str(it.get("acceptance") or "").strip()[:1000]

        cleaned.append({
            "title": title[:200],
            "description": str(it.get("description") or "")[:4000],
            "category": cat,
            "impact": impact,
            "effort": effort,
            "files": files,
            "acceptance": acceptance,
        })

    picked_idx: list[int] = []
    for x in picked:
        try:
            i = int(x)
            if 0 <= i < len(cleaned):
                picked_idx.append(i)
        except (TypeError, ValueError):
            continue
    # Fallback: если не прислал picked_ids - берём 3-6 лучших по impact/effort.
    if not picked_idx and cleaned:
        scored = sorted(
            enumerate(cleaned),
            key=lambda p: (p[1]["impact"] - p[1]["effort"] * 0.5, p[1]["impact"]),
            reverse=True,
        )
        picked_idx = [i for i, _ in scored[: min(5, max(3, len(cleaned) // 3))]]
    return {"all": cleaned, "picked_indices": picked_idx}


# ── DB helpers ────────────────────────────────────────────────────────────
def start_run(project_id: int, mode: str, max_cycles: int,
              focus_hint: str = "", focus_categories: str = "") -> int:
    """Создать запись improve_runs и вернуть id."""
    if mode not in ("controlled", "auto"):
        mode = "controlled"
    try:
        mc = int(max_cycles)
    except (TypeError, ValueError):
        mc = 1
    # cycle_num = следующий после последнего
    with db() as conn:
        last = conn.execute(
            "SELECT MAX(cycle_num) AS m FROM improve_runs WHERE project_id=?",
            (project_id,),
        ).fetchone()
        cycle = int((last["m"] or 0) + 1)
        cur = conn.execute(
            "INSERT INTO improve_runs("
            "project_id, cycle_num, mode, max_cycles, status, started_at, focus_hint, focus_categories"
            ") VALUES (?,?,?,?,'running',?,?,?)",
            (project_id, cycle, mode, mc, time.time(),
             (focus_hint or "")[:500], (focus_categories or "")[:500]),
        )
        return int(cur.lastrowid)


def update_run(run_id: int, **fields) -> None:
    if not fields:
        return
    if "status" in fields and fields["status"] in ("done", "failed", "stopped", "rate_limited"):
        fields.setdefault("ended_at", time.time())
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE improve_runs SET {sets} WHERE id=?", (*fields.values(), run_id))


def save_suggestions(run_id: int, project_id: int, parsed: dict, raw: str) -> list[int]:
    """Сохранить все 10 идей, пометить picked индексы. Вернуть их id.

    ``files`` и ``acceptance`` из улучшения сериализуются в description в виде
    секции в конце - схема БД не меняется, но данные сохраняются.
    """
    picked_set = set(parsed.get("picked_indices") or [])
    ids: list[int] = []
    now = time.time()
    with db() as conn:
        for i, it in enumerate(parsed.get("all") or []):
            # Склеиваем description + files + acceptance в одно поле - без изменения схемы.
            desc_parts = [it.get("description", "").strip()]
            if it.get("files"):
                desc_parts.append("Файлы: " + ", ".join(it["files"]))
            if it.get("acceptance"):
                desc_parts.append("Критерии приёмки: " + it["acceptance"])
            full_desc = "\n\n".join(p for p in desc_parts if p)[:6000]

            cur = conn.execute(
                "INSERT INTO improvements("
                "run_id, project_id, title, description, category, impact, effort, "
                "picked, status, raw_source, created_at"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id, project_id,
                    it["title"], full_desc, it["category"],
                    it["impact"], it["effort"],
                    1 if i in picked_set else 0,
                    "proposed",
                    raw[:8000],
                    now,
                ),
            )
            ids.append(int(cur.lastrowid))
        conn.execute(
            "UPDATE improve_runs SET generated_count=?, picked_count=? WHERE id=?",
            (len(parsed.get("all") or []), len(picked_set), run_id),
        )
    return ids


def list_proposals(project_id: int, run_id: Optional[int] = None, status: Optional[str] = None) -> list[dict]:
    q = "SELECT * FROM improvements WHERE project_id=?"
    args: list = [project_id]
    if run_id is not None:
        q += " AND run_id=?"
        args.append(run_id)
    if status:
        q += " AND status=?"
        args.append(status)
    q += " ORDER BY picked DESC, impact DESC, id DESC"
    with db() as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]


def list_runs(project_id: int, limit: int = 50) -> list[dict]:
    with db() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM improve_runs WHERE project_id=? ORDER BY started_at DESC LIMIT ?",
            (project_id, int(limit)),
        ).fetchall()]


def previously_done_titles(project_id: int, limit: int = 20) -> list[str]:
    with db() as conn:
        rows = conn.execute(
            "SELECT title FROM improvements WHERE project_id=? AND status IN ('applied','approved') "
            "ORDER BY id DESC LIMIT ?",
            (project_id, limit),
        ).fetchall()
    return [r["title"] for r in rows]


def previously_rejected_titles(project_id: int, limit: int = 20) -> list[str]:
    """Ранее отклонённые - не хочется видеть их снова в предложениях."""
    with db() as conn:
        rows = conn.execute(
            "SELECT title FROM improvements WHERE project_id=? AND status='rejected' "
            "ORDER BY id DESC LIMIT ?",
            (project_id, limit),
        ).fetchall()
    return [r["title"] for r in rows]


# ── Analyze (Claude) ──────────────────────────────────────────────────────

# Sentinel ClaudeResult-like object returned by the batch path so callers
# never have to branch on result type.
class _BatchResult:
    """Minimal stand-in for ClaudeResult when the Batch API is used."""

    exit_code: int = 0
    rate_limited: bool = False
    rate_limit_reason: str = ""
    stderr_tail: str = ""
    timed_out: bool = False


async def _analyze_via_batch(
    *,
    project_id: int,
    run_id: int,
    cycle_num: int,
    project_name: str,
    project_path: str,
    focus_hint: str,
    focus_categories: str,
    timeout_sec: float,
) -> Optional[dict]:
    """Submit the improve analysis as a Batch API request and poll for the result.

    Returns the same ``{"parsed": ..., "raw": ..., "result": ...}`` dict as
    ``analyze_project``, or *None* if the batch path is unavailable / fails
    so the caller can fall back to the CLI path.

    Saves ``batch_id`` to ``improve_runs`` for long-running batches tracked by
    ``batch_watcher``.
    """
    import uuid

    from helm_core.services.batch_client import BatchClient
    from helm_core.services.project_context import read_project_context

    client = BatchClient()
    if not client.available:
        return None

    # Build self-contained prompt with pre-read project context.
    prev = previously_done_titles(project_id)
    prev_titles = ", ".join(f'"{t}"' for t in prev) if prev else "(ничего)"
    rej = previously_rejected_titles(project_id)
    rejected_titles = ", ".join(f'"{t}"' for t in rej) if rej else "(ничего)"
    focus_section = _build_focus_section(focus_hint, focus_categories)

    project_context = await asyncio.get_event_loop().run_in_executor(
        None, lambda: read_project_context(project_path)
    )

    prompt = PROMPT_TEMPLATE_BATCH.format(
        name=project_name,
        cycle=cycle_num,
        prev_titles=prev_titles,
        rejected_titles=rejected_titles,
        focus_section=focus_section,
        project_context=project_context,
    )

    request_id = f"improve-{run_id}-{uuid.uuid4().hex[:8]}"
    batch_id = await asyncio.get_event_loop().run_in_executor(
        None,
        lambda: client.create([
            {
                "custom_id": request_id,
                "params": {
                    "model": "claude-sonnet-4-6",
                    "max_tokens": 8192,
                    "messages": [{"role": "user", "content": prompt}],
                },
            }
        ]),
    )
    if batch_id is None:
        return None  # submission failed - caller falls back to CLI

    # Persist batch_id so batch_watcher can recover if polling times out below.
    update_run(run_id, batch_id=batch_id)
    await log_event(project_id, None, "improve.batch_submitted", {
        "run_id": run_id, "batch_id": batch_id, "request_id": request_id,
    })

    # ── Inline polling (fast path) ─────────────────────────────────────────
    # Single-request batches usually complete within a few minutes.
    # Poll for up to timeout_sec; if not done, hand off to batch_watcher.
    elapsed = 0.0
    interval = 10.0
    result_obj = _BatchResult()

    while elapsed < timeout_sec:
        await asyncio.sleep(interval)
        elapsed += interval

        status, results = await asyncio.get_event_loop().run_in_executor(
            None, lambda b=batch_id: client.poll(b)
        )

        if status == "ended":
            for r in results:
                if r["custom_id"] == request_id:
                    if r["error"]:
                        update_run(run_id, status="failed", error=f"batch: {r['error'][:200]}")
                        return {"parsed": {"all": [], "picked_indices": []}, "raw": "", "result": result_obj}
                    raw = r["content"] or ""
                    parsed = parse_suggestions(raw)
                    return {"parsed": parsed, "raw": raw, "result": result_obj}
            # Batch ended but our request_id not found - shouldn't happen.
            update_run(run_id, status="failed", error="batch: request_id not in results")
            return {"parsed": {"all": [], "picked_indices": []}, "raw": "", "result": result_obj}

        if status == "error":
            return None  # let caller fall back to CLI

        interval = min(interval * 1.5, 60.0)  # backoff up to 60 s

    # Timed out - batch_watcher will finish the job asynchronously.
    from helm_core.services.batch_watcher import create_batch_job

    create_batch_job(
        anthropic_batch_id=batch_id,
        request_id=request_id,
        job_type="improve",
        payload={
            "project_id": project_id,
            "project_name": project_name,
        },
        ref_id=run_id,
    )
    await log_event(project_id, None, "improve.batch_deferred", {
        "run_id": run_id, "batch_id": batch_id,
    })
    # Return sentinel so execute_cycle knows to keep status as 'running'
    # until batch_watcher updates it.
    result_obj.timed_out = True
    return {"parsed": {"all": [], "picked_indices": []}, "raw": "", "result": result_obj, "_deferred": True}


async def analyze_project(
    project_id: int,
    run_id: int,
    cycle_num: int,
    project_name: str,
    project_path: str,
    timeout_sec: float = 600.0,
    focus_hint: str = "",
    focus_categories: str = "",
) -> dict:
    """Запустить анализ проекта через Batch API (с fallback на Claude CLI).

    Возвращает {"parsed": {...}, "raw": "...", "result": ClaudeResult|_BatchResult}
    На rate-limit поднимет статус run и вернёт пустой parsed.
    """
    await log_event(project_id, None, "improve.cycle_started", {
        "run_id": run_id, "cycle": cycle_num,
    })

    # ── Try Batch API first (50 % cost saving) ────────────────────────────
    batch_result = await _analyze_via_batch(
        project_id=project_id,
        run_id=run_id,
        cycle_num=cycle_num,
        project_name=project_name,
        project_path=project_path,
        focus_hint=focus_hint,
        focus_categories=focus_categories,
        timeout_sec=min(timeout_sec, 600.0),
    )
    if batch_result is not None:
        return batch_result

    # ── Fallback: Claude CLI (agentic, filesystem access) ─────────────────
    prev = previously_done_titles(project_id)
    prev_titles = ", ".join(f'"{t}"' for t in prev) if prev else "(ничего)"
    rej = previously_rejected_titles(project_id)
    rejected_titles = ", ".join(f'"{t}"' for t in rej) if rej else "(ничего)"
    focus_section = _build_focus_section(focus_hint, focus_categories)
    prompt = PROMPT_TEMPLATE.format(
        name=project_name,
        cycle=cycle_num,
        prev_titles=prev_titles,
        rejected_titles=rejected_titles,
        focus_section=focus_section,
    )

    log_dir = Path(project_path) / "_helm" / "logs" / "improve"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = str(log_dir / f"cycle-{cycle_num}-{int(time.time())}.log")

    result = await claude_runner.run(
        prompt=prompt,
        cwd=project_path,
        log_path=log_path,
        timeout_sec=timeout_sec,
    )

    raw_out = ""
    try:
        content = Path(log_path).read_text(encoding="utf-8", errors="replace")
        marker = "--- output ---"
        idx = content.find(marker)
        raw_out = content[idx + len(marker) :] if idx >= 0 else content
    except OSError:
        raw_out = ""

    if result.rate_limited:
        update_run(run_id, status="rate_limited", error=(result.rate_limit_reason or "rate_limit"))
        await log_event(project_id, None, "improve.rate_limited", {"run_id": run_id})
        return {"parsed": {"all": [], "picked_indices": []}, "raw": raw_out, "result": result}

    if result.exit_code != 0:
        update_run(run_id, status="failed", error=f"claude exit={result.exit_code}")
        await log_event(
            project_id,
            None,
            "improve.failed",
            {"run_id": run_id, "exit_code": result.exit_code, "tail": result.stderr_tail[-800:]},
        )
        return {"parsed": {"all": [], "picked_indices": []}, "raw": raw_out, "result": result}

    parsed = parse_suggestions(raw_out)
    return {"parsed": parsed, "raw": raw_out, "result": result}


# ── Apply picked → tasks ──────────────────────────────────────────────────
def _split_desc_acceptance(desc: str) -> tuple[str, str]:
    """Вытащить из description секцию ``Критерии приёмки:`` → отдельно для task.acceptance.

    Возвращает (description_без_acceptance, acceptance).
    Если acceptance не найден - второй элемент = "".
    """
    if not desc:
        return "", ""
    marker = "Критерии приёмки:"
    idx = desc.find(marker)
    if idx < 0:
        return desc, ""
    acceptance = desc[idx + len(marker):].strip()
    rest = desc[:idx].rstrip()
    return rest, acceptance[:2000]


def convert_approved_to_tasks(project_id: int, run_id: int) -> list[int]:
    """Все improvements в статусе 'approved' (+picked=1 если controlled/auto) конвертим в tasks.

    Acceptance извлекается из description и пишется в ``tasks.acceptance``.
    """
    task_ids: list[int] = []
    now = time.time()
    with db() as conn:
        # approved ИЛИ (picked=1 И status=proposed в auto-режиме) - забираем роутом отдельно
        rows = conn.execute(
            "SELECT * FROM improvements WHERE run_id=? AND status='approved'",
            (run_id,),
        ).fetchall()
        max_order = conn.execute(
            "SELECT COALESCE(MAX(queue_order), 0) AS m FROM tasks WHERE project_id=?",
            (project_id,),
        ).fetchone()["m"]
        for i, r in enumerate(rows):
            raw_desc = r["description"] or ""
            desc_clean, acceptance = _split_desc_acceptance(raw_desc)
            # Fallback acceptance - если Claude не дал, собираем шаблон
            if not acceptance:
                acceptance = (
                    f"Изменения реализованы согласно описанию; "
                    f"проект запускается без ошибок; "
                    f"категория: {r['category']}"
                )
            if r["user_note"]:
                desc_clean = (desc_clean + "\n\n---\n[note]: " + r["user_note"]).strip()
            full_desc = "[auto-improve] " + desc_clean if desc_clean else "[auto-improve]"
            cur = conn.execute(
                "INSERT INTO tasks("
                "project_id, title, description, priority, mode, status, queue_order, "
                "acceptance, created_at"
                ") VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    project_id,
                    r["title"],
                    full_desc,
                    max(1, 6 - int(r["impact"] or 3)),   # impact 5 → priority 1 (high)
                    "autopilot",
                    "queued",
                    max_order + (i + 1) * 10,
                    acceptance,
                    now,
                ),
            )
            tid = int(cur.lastrowid)
            task_ids.append(tid)
            conn.execute(
                "UPDATE improvements SET status='applied', task_id=?, decided_at=? WHERE id=?",
                (tid, now, r["id"]),
            )
    return task_ids


def auto_approve_picked(run_id: int) -> int:
    """В auto-режиме: превратить все picked=1 в approved."""
    with db() as conn:
        cur = conn.execute(
            "UPDATE improvements SET status='approved', decided_at=? "
            "WHERE run_id=? AND picked=1 AND status='proposed'",
            (time.time(), run_id),
        )
        return int(cur.rowcount or 0)


# ── Cycle loop ────────────────────────────────────────────────────────────
async def execute_cycle(project_id: int, run_id: int, mode: str, cycle_num: int) -> str:
    """Один полный цикл:

    controlled: generate → save → status='awaiting_review' (ждёт ручного apply)
    auto: generate → save → auto_approve_picked → convert_approved_to_tasks
          → если max_cycles позволяет, стартуем следующий.
    Возвращает новый статус run ('awaiting_review' | 'done' | 'failed' | 'rate_limited' | 'stopped').
    """
    with db() as conn:
        proj = conn.execute(
            "SELECT * FROM projects WHERE id=? AND deleted_at IS NULL", (project_id,),
        ).fetchone()
        run_row = conn.execute("SELECT * FROM improve_runs WHERE id=?", (run_id,)).fetchone()
    if not proj:
        update_run(run_id, status="failed", error="project not found")
        return "failed"

    focus_hint = (run_row["focus_hint"] if run_row else "") or ""
    focus_categories = (run_row["focus_categories"] if run_row else "") or ""

    out = await analyze_project(
        project_id=project_id,
        run_id=run_id,
        cycle_num=cycle_num,
        project_name=proj["name"],
        project_path=proj["path"],
        focus_hint=focus_hint,
        focus_categories=focus_categories,
    )

    # Batch was submitted but timed out inline - batch_watcher will complete it.
    if out.get("_deferred"):
        return "batch_pending"

    if out["result"].rate_limited:
        return "rate_limited"
    parsed = out["parsed"]
    if not parsed.get("all"):
        update_run(run_id, status="failed", error="no suggestions parsed")
        await log_event(
            project_id,
            None,
            "improve.cycle_failed",
            {"run_id": run_id, "reason": "parse_empty"},
        )
        return "failed"

    save_suggestions(run_id, project_id, parsed, out["raw"])
    await log_event(project_id, None, "improve.cycle_proposed", {
        "run_id": run_id,
        "cycle": cycle_num,
        "generated": len(parsed["all"]),
        "picked": len(parsed["picked_indices"]),
    })

    if mode == "controlled":
        update_run(run_id, status="awaiting_review")
        return "awaiting_review"

    # auto - сразу одобряем picked и конвертим
    n = auto_approve_picked(run_id)
    task_ids = convert_approved_to_tasks(project_id, run_id)
    update_run(run_id, status="done")
    await log_event(project_id, None, "improve.cycle_applied", {
        "run_id": run_id, "approved": n, "tasks_created": len(task_ids),
    })
    return "done"


def get_stats(project_id: int) -> dict:
    """Агрегированная статистика улучшений проекта."""
    with db() as conn:
        total_runs = conn.execute(
            "SELECT COUNT(*) AS n FROM improve_runs WHERE project_id=?", (project_id,),
        ).fetchone()["n"]
        status_counts = conn.execute(
            "SELECT status, COUNT(*) AS n FROM improvements WHERE project_id=? GROUP BY status",
            (project_id,),
        ).fetchall()
        by_category = conn.execute(
            "SELECT category, COUNT(*) AS total, "
            "SUM(CASE WHEN status='applied' THEN 1 ELSE 0 END) AS applied "
            "FROM improvements WHERE project_id=? GROUP BY category ORDER BY applied DESC, total DESC",
            (project_id,),
        ).fetchall()
        last_applied = conn.execute(
            "SELECT title, category, decided_at, task_id "
            "FROM improvements WHERE project_id=? AND status='applied' "
            "ORDER BY decided_at DESC LIMIT 5",
            (project_id,),
        ).fetchall()
    sc = {r["status"]: r["n"] for r in status_counts}
    return {
        "total_runs": int(total_runs),
        "total_generated": sum(r["n"] for r in status_counts),
        "total_applied": sc.get("applied", 0),
        "total_approved": sc.get("approved", 0),
        "total_rejected": sc.get("rejected", 0),
        "total_deferred": sc.get("deferred", 0),
        "by_category": [dict(r) for r in by_category],
        "last_applied": [dict(r) for r in last_applied],
    }


async def run_background(project_id: int, mode: str, max_cycles: int,
                         focus_hint: str = "", focus_categories: str = "") -> None:
    """Цикл улучшений в фоне (для auto и auto до лимита).

    Если ``mode='controlled'`` - выполнит один цикл и остановится (awaiting_review).
    """
    cycle = 0
    while True:
        cycle += 1
        # rate-limit guard
        if _rl.current():
            await log_event(project_id, None, "improve.cycle_skipped",
                             {"reason": "rate_limited"})
            return
        run_id = start_run(project_id, mode, max_cycles,
                           focus_hint=focus_hint, focus_categories=focus_categories)
        status = await execute_cycle(project_id, run_id, mode, cycle)
        # batch_pending: analysis submitted to Batch API, watcher will complete it.
        if status in ("awaiting_review", "failed", "rate_limited", "stopped", "batch_pending"):
            return
        # auto & done - смотрим нужно ли продолжать
        if max_cycles > 0 and cycle >= max_cycles:
            return
        if max_cycles < 0 and _rl.current():  # до-упора-лимита
            await log_event(project_id, None, "improve.cycle_stopped_rl", {"cycle": cycle})
            return
        # короткая пауза, чтобы лог-поток распараллелился
        await asyncio.sleep(2.0)
