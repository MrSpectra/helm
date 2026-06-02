"""/rate-limit/* - state, override, manual report/clear.

Frontend flow:
  * GET  /rate-limit/state    - is it active right now + reset_at + remaining seconds
  * POST /rate-limit/report   - external process (e.g. claude_runner) reports a hit
  * POST /rate-limit/clear    - manually clear the active row (I waited out the reset)
  * POST /rate-limit/override - toggle allow_over_limit (temporary "ignore limit" switch)
  * GET  /rate-limit/history  - last N rows for audit/timeline
"""
from __future__ import annotations

import time
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from helm_core import rate_limit, settings_store
from helm_core.db import db
from helm_core.events import log_event

router = APIRouter(tags=["rate_limit"])

# In-memory cache for /rate-limit/usage (TTL 60s - avoids re-scanning JSONL on every poll)
_usage_cache: dict = {}
_usage_cache_ts: float = 0.0
_USAGE_CACHE_TTL = 60.0  # seconds

# Claude Pro/Max 5-hour rolling window.
# Сколько сессий (iteration.started / task.started) считается "100%" - софт-лимит.
# Настраивается через settings_store["rate_limit_soft_cap"].
WINDOW_SECONDS = 5 * 3600  # 5 часов
DEFAULT_SOFT_CAP = 50       # консервативная оценка (Pro ~50/5h, Max - больше)


class RateLimitReport(BaseModel):
    reason: Optional[str] = "rate_limit"
    reset_at: Optional[float] = None        # epoch seconds
    reset_in_minutes: Optional[int] = None  # convenience alternative
    source: Optional[str] = "manual"
    raw: Optional[str] = ""


class OverrideToggle(BaseModel):
    allow: bool


def _shape(active: Optional[dict]) -> dict:
    if not active:
        return {"limited": False, "active": None, "remaining_sec": 0}
    reset_at = active.get("reset_at")
    remaining = int(max(0, (reset_at or 0) - time.time())) if reset_at else 0
    return {
        "limited": True,
        "active": active,
        "remaining_sec": remaining,
    }


@router.get("/rate-limit/state")
def state() -> dict:
    active = rate_limit.current()
    return {
        **_shape(active),
        "respect_rate_limits": bool(settings_store.get("respect_rate_limits")),
        "allow_over_limit": bool(settings_store.get("allow_over_limit")),
        "check_interval_sec": int(settings_store.get("rate_limit_check_interval_sec") or 3600),
    }


@router.post("/rate-limit/report")
async def report(body: RateLimitReport) -> dict:
    """Record a rate-limit hit. Called by claude_runner after detection."""
    reset_at = body.reset_at
    if reset_at is None and body.reset_in_minutes is not None:
        reset_at = time.time() + max(0, int(body.reset_in_minutes)) * 60
    row = rate_limit.record_hit(
        reset_at=reset_at,
        reason=body.reason or "rate_limit",
        source=body.source or "manual",
        raw=body.raw or "",
    )
    await log_event(None, None, "rate_limit.hit", {
        "id": row.get("id"),
        "reset_at": row.get("reset_at"),
        "reason": row.get("reason"),
        "source": row.get("source"),
    })
    return {"ok": True, "state": _shape(row)}


@router.post("/rate-limit/clear")
async def clear() -> dict:
    cleared = rate_limit.clear_if_active("manual clear via API")
    if cleared:
        await log_event(None, None, "rate_limit.reset", {
            "id": cleared["id"],
            "manual": True,
        })
    return {"ok": True, "cleared": cleared}


@router.post("/rate-limit/override")
async def override(body: OverrideToggle) -> dict:
    settings_store.set("allow_over_limit", bool(body.allow))
    await log_event(None, None, "rate_limit.override", {"allow": bool(body.allow)})
    return {"ok": True, "allow_over_limit": bool(body.allow)}


@router.get("/rate-limit/history")
def history(limit: int = 50) -> dict:
    rows = rate_limit.history(limit=limit)
    return {"rows": rows, "count": len(rows)}


@router.get("/rate-limit/diag")
def diag() -> dict:
    """Диагностика парсера usage. Полезно когда % в шапке кажется кривым.

    Показывает сколько jsonl-файлов нашлось, сколько assistant-строк,
    сколько уникальных msg_id. Если ``n_jsonl == 0`` - Claude Code
    хранит сессии в нестандартном пути; настрой ``claude_projects_dir``.
    """
    from helm_core.services import claude_local_usage as clu
    from pathlib import Path as _P

    pdir_override = (settings_store.get("claude_projects_dir") or "").strip()
    pdir = _P(pdir_override) if pdir_override else clu.default_projects_dir()
    return {
        **clu._diagnose(pdir),
        "default_projects_dir": str(clu.default_projects_dir()),
        "override": pdir_override or None,
    }


@router.get("/rate-limit/usage")
def usage() -> dict:
    """Расход лимита Claude Pro/Max за текущее 5h-окно.

    Источник данных - локальные сессии Claude Code в ``~/.claude/projects/``.
    Это ЕДИНСТВЕННЫЙ источник, который видит и интерактивные сессии Claude
    Code, и Cowork-mode, и headless-запуски. ``token_usage`` (старый источник
    через stream-json result) здесь не используется - он покрывал только то
    что Helm сам запускал и часто отдавал $0 на Pro-подписке.

    Поля ответа (старая форма сохранена для совместимости фронта):
      * percent          - % от ``pro_5h_budget_usd`` за текущее окно
      * cost_usd         - USD-equivalent потрачено за окно
      * used_sessions    - кол-во assistant-ответов за окно
      * window_start     - epoch старта окна (или None если окно пустое)
      * window_ends_at   - epoch сброса (window_start + 5h, или None)
      * reset_in_sec     - секунд до сброса
      * plan_reset_at    - alias of window_ends_at (compat)
      * is_overage       - False (мы не различаем overage без API)
      * by_model         - разбивка по моделям {opus,sonnet,haiku}
      * today/week/total - справочные счётчики
      * limited/active/remaining_sec - hard-лимит из rate_limit_state
      * available        - найдена ли папка ~/.claude/projects/
    """
    global _usage_cache, _usage_cache_ts
    import logging as _logging

    from helm_core.services import claude_local_usage as clu
    from pathlib import Path as _P

    now = time.time()

    if _usage_cache and (now - _usage_cache_ts) < _USAGE_CACHE_TTL:
        _logging.getLogger(__name__).debug(
            "rate_limit.usage cache hit (age=%.1fs)", now - _usage_cache_ts
        )
        # Пересчитываем только volatile-поля, не перечитывая диск
        active = rate_limit.current()
        cached = dict(_usage_cache)
        cached.update(_shape(active))
        cached["allow_over_limit"] = bool(settings_store.get("allow_over_limit"))
        _RESET_HOURS_c = (3, 8, 13, 18, 23)
        import datetime as _dt_c
        _today_c = _dt_c.datetime.now().date()
        _slots_c = [_dt_c.datetime.combine(_today_c, _dt_c.time(h, 0, 0)) for h in _RESET_HOURS_c]
        _cands_c = [s for s in _slots_c if s.timestamp() > now + 5]
        if not _cands_c:
            _cands_c = [_dt_c.datetime.combine(
                _today_c + _dt_c.timedelta(days=1),
                _dt_c.time(_RESET_HOURS_c[0], 0, 0),
            )]
        _next_c = min(_cands_c)
        cached["scheduled_next_reset"] = _next_c.timestamp()
        cached["scheduled_reset_in_sec"] = int(max(0, _next_c.timestamp() - now))
        cached["reset_in_sec"] = int(max(0, (cached.get("window_ends_at") or 0) - now))
        return cached

    _logging.getLogger(__name__).debug("rate_limit.usage cache miss - scanning JSONL")

    # Следующий слот сброса по расписанию (03:00/08:00/13:00/18:00/23:00)
    import datetime as _dt
    _RESET_HOURS = (3, 8, 13, 18, 23)
    _today = _dt.datetime.now().date()
    _slots = [_dt.datetime.combine(_today, _dt.time(h, 0, 0)) for h in _RESET_HOURS]
    _candidates = [s for s in _slots if s.timestamp() > now + 5]
    if not _candidates:
        _tomorrow = _today + _dt.timedelta(days=1)
        _candidates = [_dt.datetime.combine(_tomorrow, _dt.time(_RESET_HOURS[0], 0, 0))]
    _next_slot = min(_candidates)
    scheduled_next_reset = _next_slot.timestamp()
    scheduled_reset_in_sec = int(max(0, scheduled_next_reset - now))

    # Бюджет окна
    try:
        budget = float(settings_store.get("pro_5h_budget_usd") or 0)
    except (TypeError, ValueError):
        budget = 0.0
    if budget <= 0:
        budget = clu.DEFAULT_PRO_BUDGET_USD

    # Папка с сессиями (override → settings)
    pdir_override = (settings_store.get("claude_projects_dir") or "").strip()
    pdir = _P(pdir_override) if pdir_override else clu.default_projects_dir()

    s = clu.summary(now=now, projects_dir=pdir, budget_usd=budget)

    active = rate_limit.current()
    result = {
        # Новые поля из walker
        "percent": s["percent"],
        "cost_usd": s["used_usd"],
        "budget_usd": s["budget_usd"],
        "used_sessions": s["msgs_in_window"],
        "input_tokens": s.get("input_tokens", 0),
        "output_tokens": s.get("output_tokens", 0),
        "cache_read_tokens": s.get("cache_read_tokens", 0),
        "cache_create_tokens": s.get("cache_create_tokens", 0),
        "by_model": s.get("by_model", {}),
        "today": s.get("today", {}),
        "week": s.get("week", {}),
        "total": s.get("total", {}),
        # Старые поля для совместимости фронта
        "plan_reset_at": s["window_ends_at"],
        "is_overage": False,
        "soft_cap": 0,
        "window_start": s["window_start"],
        "window_ends_at": s["window_ends_at"],
        "reset_in_sec": s["reset_in_sec"],
        # Источник + наличие
        "source": s["source"],
        "available": s["available"],
        "projects_dir": s["projects_dir"],
        # Hard-лимит из rate_limit_state (не путать с %)
        **_shape(active),
        "allow_over_limit": bool(settings_store.get("allow_over_limit")),
        # Расписание сброса (фиксированные слоты 03/08/13/18/23)
        "scheduled_next_reset": scheduled_next_reset,
        "scheduled_reset_in_sec": scheduled_reset_in_sec,
        "schedule_slots": [f"{h:02d}:00" for h in _RESET_HOURS],
    }
    # Сохраняем в кэш только стабильные поля (без volatile rate_limit/allow_over_limit)
    _usage_cache = {k: v for k, v in result.items() if k not in (
        "limited", "active", "remaining_sec", "allow_over_limit",
        "scheduled_next_reset", "scheduled_reset_in_sec", "reset_in_sec",
    )}
    _usage_cache_ts = now
    return result
