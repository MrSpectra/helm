"""Чтение истории сессий Claude Code из ~/.claude/projects/.

Источник: ~/.claude/projects/<dir-hash>/<session>.jsonl (top-level)
+ <dir-hash>/<session>/subagents/*.jsonl (субагенты, исключаются из списка).

Отдельно от claude_local_usage.py (тот про токены/лимиты/цену) - здесь
метаданные сессий и транскрипты для UI-вкладки Claude Hub. Без FastAPI-зависимостей.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

# Цену считаем через публичный cost_for из claude_local_usage (не дублируем тарифы).
try:
    from helm_core.services.claude_local_usage import cost_for as _cost_for
except Exception:  # pragma: no cover - модуль цены опционален
    _cost_for = None


def _cost_usd(model, inp: int, out: int, cache_create: int, cache_read: int) -> float:
    """USD-стоимость по тарифам claude_local_usage. 0.0 если тарифы недоступны."""
    if _cost_for is None:
        return 0.0
    try:
        return _cost_for(model, inp, out, cache_create, cache_read)
    except Exception:
        return 0.0


def default_projects_dir() -> Path:
    """Где Claude Code хранит сессии (учитывает CLAUDE_HOME)."""
    env = os.environ.get("CLAUDE_HOME")
    base = Path(env) if env else (Path.home() / ".claude")
    return base / "projects"


def _extract_text(content) -> str:
    """Текст из message.content (строка или список блоков). Берём только text-блоки."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "\n".join(p for p in parts if p)
    return ""


def _iter_lines(jsonl_file: Path) -> Iterator[dict]:
    """Итерация по распарсенным JSON-объектам файла, битые строки пропускаем."""
    try:
        with open(jsonl_file, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    logger.debug("skipping malformed line in %s", jsonl_file)
                    continue
    except OSError as e:
        logger.debug("cannot read %s: %s", jsonl_file, e)
        return


def _session_meta(jsonl_file: Path) -> Optional[dict]:
    """Извлечь метаданные одной сессии. None если в файле нет сообщений.

    tokens/cost - только top-level (без субагентов), для быстрой ориентировки
    в строке списка. Полная аналитика с субагентами - в usage_stats().
    """
    cwd: Optional[str] = None
    model: Optional[str] = None
    started: Optional[str] = None
    last_active: Optional[str] = None
    msg_count = 0
    preview: Optional[str] = None
    in_tok = out_tok = cache_r = cache_c = 0

    for entry in _iter_lines(jsonl_file):
        etype = entry.get("type")
        ts = entry.get("timestamp")
        if entry.get("cwd"):
            cwd = entry["cwd"]
        if ts:
            if started is None:
                started = ts
            last_active = ts
        if etype == "user":
            msg_count += 1
            if preview is None:
                content = entry.get("message", {}).get("content")
                preview_text = _extract_text(content)
                if preview_text:
                    preview = preview_text[:120]
        elif etype == "assistant":
            msg_count += 1
            msg = entry.get("message", {})
            if msg.get("model"):
                model = msg["model"]
            u = msg.get("usage") or {}
            in_tok += int(u.get("input_tokens", 0) or 0)
            out_tok += int(u.get("output_tokens", 0) or 0)
            cache_r += int(u.get("cache_read_input_tokens", 0) or 0)
            cache_c += int(u.get("cache_creation_input_tokens", 0) or 0)

    if started is None:
        return None

    project = Path(cwd).name if cwd else jsonl_file.parent.name
    return {
        "session_id": jsonl_file.stem,
        "project": project,
        "cwd": cwd,
        "started": started,
        "last_active": last_active,
        "msg_count": msg_count,
        "model": model,
        "preview": preview,
        "tokens": in_tok + out_tok + cache_r + cache_c,
        "cost_usd": round(_cost_usd(model, in_tok, out_tok, cache_c, cache_r), 4),
    }


def list_sessions(projects_dir: Optional[Path] = None) -> list[dict]:
    """Все top-level сессии с метаданными, сортировка last_active desc.

    Субагенты (<session>/subagents/*.jsonl) исключаются.
    """
    pdir = projects_dir or default_projects_dir()
    if not pdir.exists():
        return []
    out: list[dict] = []
    for jsonl_file in pdir.glob("*/*.jsonl"):
        if "subagents" in jsonl_file.parts:
            continue
        meta = _session_meta(jsonl_file)
        if meta:
            out.append(meta)
    out.sort(key=lambda s: s["last_active"] or "", reverse=True)
    return out


def read_transcript(session_id: str, projects_dir: Optional[Path] = None) -> Optional[dict]:
    """Транскрипт сессии: упорядоченный список {role, text, timestamp, model}.

    None если файл сессии не найден. Не-диалоговые записи (snapshot, tool meta)
    пропускаются; tool_use/thinking-блоки в text не попадают.
    """
    pdir = projects_dir or default_projects_dir()
    matches = list(pdir.glob(f"*/{session_id}.jsonl"))
    if not matches:
        return None

    messages: list[dict] = []
    for entry in _iter_lines(matches[0]):
        etype = entry.get("type")
        if etype not in ("user", "assistant"):
            continue
        message = entry.get("message", {})
        text = _extract_text(message.get("content"))
        if not text:
            continue
        messages.append({
            "role": message.get("role", etype),
            "text": text,
            "timestamp": entry.get("timestamp"),
            "model": message.get("model"),
        })
    return {"session_id": session_id, "messages": messages}


def _live_meta(jsonl_file: Path, now: float, mtime: float) -> Optional[dict]:
    """Телеметрия одной недавно активной сессии: токены, модель, статус, спарклайн."""
    cwd: Optional[str] = None
    model: Optional[str] = None
    last_active: Optional[str] = None
    in_tok = out_tok = cache_r = cache_c = msg_count = 0
    spark: list[int] = []

    for entry in _iter_lines(jsonl_file):
        if entry.get("cwd"):
            cwd = entry["cwd"]
        ts = entry.get("timestamp")
        if ts:
            last_active = ts
        etype = entry.get("type")
        if etype in ("user", "assistant"):
            msg_count += 1
        if etype == "assistant":
            msg = entry.get("message", {})
            if msg.get("model"):
                model = msg["model"]
            u = msg.get("usage") or {}
            o = int(u.get("output_tokens", 0) or 0)
            in_tok += int(u.get("input_tokens", 0) or 0)
            out_tok += o
            cache_r += int(u.get("cache_read_input_tokens", 0) or 0)
            cache_c += int(u.get("cache_creation_input_tokens", 0) or 0)
            if o:
                spark.append(o)

    if msg_count == 0:
        return None

    idle = max(0, int(now - mtime))
    project = Path(cwd).name if cwd else jsonl_file.parent.name
    return {
        "session_id": jsonl_file.stem,
        "project": project,
        "model": model,
        "status": "active" if idle < 60 else "idle",
        "idle_sec": idle,
        "last_active": last_active,
        "msg_count": msg_count,
        "tokens": in_tok + out_tok + cache_r + cache_c,
        "output_tokens": out_tok,
        "cache_tokens": cache_r + cache_c,
        "cost_usd": round(_cost_usd(model, in_tok, out_tok, cache_c, cache_r), 4),
        "spark": spark[-24:],
    }


def live_sessions(window_min: int = 10, projects_dir: Optional[Path] = None) -> list[dict]:
    """Сессии, чей .jsonl менялся за последние window_min минут (живые/недавние).

    Статус active (<60s простоя) / idle. Сортировка: самые активные сверху.
    Субагенты исключаются.
    """
    pdir = projects_dir or default_projects_dir()
    if not pdir.exists():
        return []
    now = time.time()
    cutoff = now - window_min * 60
    out: list[dict] = []
    for jsonl_file in pdir.glob("*/*.jsonl"):
        if "subagents" in jsonl_file.parts:
            continue
        try:
            mtime = jsonl_file.stat().st_mtime
        except OSError:
            continue
        if mtime < cutoff:
            continue
        meta = _live_meta(jsonl_file, now, mtime)
        if meta:
            out.append(meta)
    out.sort(key=lambda s: s["idle_sec"])
    return out


def usage_stats(days: int = 14, projects_dir: Optional[Path] = None) -> dict:
    """Агрегат токенов и затрат по дням и моделям за последние `days` дней.

    Переиспользует claude_local_usage.walk_rows (корректный last-wins дедуп
    стрим-частиц + учёт субагентских токенов, где сидит большая часть расхода).
    """
    try:
        from helm_core.services import claude_local_usage as clu
    except Exception:  # pragma: no cover
        return {"days": days, "daily": [], "by_model": [], "totals": {"tokens": 0, "cost_usd": 0.0, "msgs": 0}}

    import datetime as _dt

    cutoff = time.time() - days * 86400
    daily: dict[str, dict] = {}
    by_model: dict[str, dict] = {}
    tot_tokens = 0
    tot_cost = 0.0
    tot_msgs = 0

    for r in clu.walk_rows(projects_dir):
        if not r.ts or r.ts < cutoff:
            continue
        toks = r.input_tokens + r.output_tokens + r.cache_read + r.cache_create
        cost = r.cost_usd
        date = _dt.datetime.fromtimestamp(r.ts).strftime("%Y-%m-%d")
        d = daily.setdefault(date, {"date": date, "tokens": 0, "cost_usd": 0.0, "msgs": 0})
        d["tokens"] += toks
        d["cost_usd"] += cost
        d["msgs"] += 1
        mk = clu._model_key(r.model)
        m = by_model.setdefault(mk, {"model": mk, "tokens": 0, "cost_usd": 0.0, "msgs": 0})
        m["tokens"] += toks
        m["cost_usd"] += cost
        m["msgs"] += 1
        tot_tokens += toks
        tot_cost += cost
        tot_msgs += 1

    daily_list = [daily[k] for k in sorted(daily)]
    for d in daily_list:
        d["cost_usd"] = round(d["cost_usd"], 2)
    by_model_list = sorted(by_model.values(), key=lambda x: x["cost_usd"], reverse=True)
    for m in by_model_list:
        m["cost_usd"] = round(m["cost_usd"], 2)

    return {
        "days": days,
        "daily": daily_list,
        "by_model": by_model_list,
        "totals": {"tokens": tot_tokens, "cost_usd": round(tot_cost, 2), "msgs": tot_msgs},
    }
