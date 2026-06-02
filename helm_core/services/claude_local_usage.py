"""Реальный парсер потребления Claude Code (для Pro/Max-подписки).

Источник данных - ``~/.claude/projects/<dir-hash>/<session>.jsonl``.
Каждый assistant-ответ Claude Code пишется туда строкой::

    {"type":"assistant","message":{"id":"msg_...","model":"claude-opus-4-7",
        "usage":{"input_tokens":6,"output_tokens":199,
                 "cache_read_input_tokens":19421,
                 "cache_creation_input_tokens":35124,
                 "cache_creation":{"ephemeral_5m_input_tokens":0,
                                   "ephemeral_1h_input_tokens":35124},
                 "service_tier":"standard"}},
     "timestamp":"2026-04-26T02:19:52.327Z", "sessionId":"...", ...}

Старая логика Helm слушала только stream-json от *своих* `claude --print`
подпроцессов и игнорировала всё остальное (интерактивные сессии, Cowork
и т. д.) - поэтому "Usage"-бейдж показывал нули. Здесь мы сканируем все
session-файлы и считаем честно.

Дедупликация: один и тот же ``message.id`` может встретиться несколько
раз внутри jsonl (Claude Code дописывает блоки ответа разными строками).
Берём первую увиденную ``usage`` для каждого ``(file, msg_id)``.

Окно: на Pro-плане Anthropic усредняет лимит по 5-часовому rolling-окну.
Точный момент начала окна без обращения к API нам неизвестен; используем
прагматичную эвристику: окно стартует с самого раннего assistant-сообщения
за последние 5 часов и заканчивается через 5 ч после него. Если за
последние 5 ч ничего не было - окно "сброшено", 0%.

Цена считается локально через ``MODEL_PRICING`` (USD за 1M токенов).
% от лимита = used_usd / pro_5h_budget_usd * 100. Бюджет настраивается
через ``pro_5h_budget_usd`` (settings).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, Optional

# ── Пути ───────────────────────────────────────────────────────
def default_projects_dir() -> Path:
    """Где Claude Code хранит сессии."""
    env = os.environ.get("CLAUDE_HOME")
    base = Path(env) if env else (Path.home() / ".claude")
    return base / "projects"


# ── Прайс-лист (USD за 1M токенов, ставки на 2026-04) ───────────
# (input, output, cache_creation, cache_read)
# Если модель неизвестна - fallback на Sonnet.
MODEL_PRICING: dict[str, tuple[float, float, float, float]] = {
    # Opus 4.x
    "opus":    (15.0, 75.0, 18.75, 1.50),
    # Sonnet 4.x (default)
    "sonnet":  ( 3.0, 15.0,  3.75, 0.30),
    # Haiku 4.x
    "haiku":   ( 1.0,  5.0,  1.25, 0.10),
}
DEFAULT_PRICING_KEY = "sonnet"

# Окно Pro-плана.
WINDOW_SECONDS = 5 * 3600

# Дефолтный бюджет (USD-equivalent) на одно 5h-окно. Для Pro эмпирически
# ≈ $5-8, для Max 5× ≈ $20-35. Юзер может править через settings.
DEFAULT_PRO_BUDGET_USD = 50.0  # Max 5× subscription


def _model_key(model: str) -> str:
    """Сматчить произвольное имя модели на ключ прайс-листа."""
    if not model:
        return DEFAULT_PRICING_KEY
    m = model.lower()
    for k in MODEL_PRICING:
        if k in m:
            return k
    return DEFAULT_PRICING_KEY


def cost_for(model: str, input_t: int, output_t: int,
             cache_create: int, cache_read: int) -> float:
    """USD-equivalent для одного assistant-ответа."""
    inp, out, cc, cr = MODEL_PRICING[_model_key(model)]
    return (
        input_t      * inp / 1_000_000.0
        + output_t   * out / 1_000_000.0
        + cache_create * cc / 1_000_000.0
        + cache_read   * cr / 1_000_000.0
    )


# ── Структуры ──────────────────────────────────────────────────
@dataclass
class UsageRow:
    ts: float                  # epoch seconds
    model: str
    session_id: str
    msg_id: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_create: int = 0

    @property
    def cost_usd(self) -> float:
        return cost_for(
            self.model, self.input_tokens, self.output_tokens,
            self.cache_create, self.cache_read,
        )


# ── Парсер ─────────────────────────────────────────────────────
def _parse_ts(s: str) -> Optional[float]:
    if not s:
        return None
    try:
        # ISO 8601 с Z
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return dt.datetime.fromisoformat(s).timestamp()
    except (ValueError, TypeError):
        return None


def _iter_jsonl(path: Path) -> Iterator[dict]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    yield json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
    except OSError:
        return


def walk_rows(projects_dir: Optional[Path] = None) -> Iterator[UsageRow]:
    """Стримит UsageRow по всем session-файлам и subagent-файлам.

    Сканирует **рекурсивно** все ``*.jsonl`` внутри ``projects_dir`` -
    включая ``<session>/subagents/agent-*.jsonl`` (там Task-tool вызовы,
    где обычно лежит большая часть токенов).

    Дедупликация: один ``message.id`` может встречаться в jsonl-файле
    несколько раз - это стрим-частицы одного и того же ответа Claude.
    Первая частица содержит промежуточные ``output_tokens`` (typically
    маленькое число), последняя - финальные. Берём **последнюю** запись
    для каждого ``msg_id`` (across all files), чтобы счётчик был точным.
    """
    pdir = projects_dir or default_projects_dir()
    if not pdir.exists() or not pdir.is_dir():
        return
    # Глобальный last-wins дедуп: msg_id → UsageRow
    by_mid: dict[str, UsageRow] = {}
    # Записи без msg_id (на всякий случай) - копим как есть, без дедупа
    no_id_rows: list[UsageRow] = []
    for f in pdir.rglob("*.jsonl"):
        if not f.is_file():
            continue
        for obj in _iter_jsonl(f):
            if obj.get("type") != "assistant":
                continue
            msg = obj.get("message") or {}
            u = msg.get("usage") or {}
            if not u:
                continue
            mid = msg.get("id") or ""
            ts = _parse_ts(obj.get("timestamp", "")) or 0.0
            row = UsageRow(
                ts=ts,
                model=str(msg.get("model") or ""),
                session_id=str(obj.get("sessionId") or f.parent.name),
                msg_id=mid,
                input_tokens=int(u.get("input_tokens", 0) or 0),
                output_tokens=int(u.get("output_tokens", 0) or 0),
                cache_read=int(u.get("cache_read_input_tokens", 0) or 0),
                cache_create=int(u.get("cache_creation_input_tokens", 0) or 0),
            )
            if mid:
                # last-wins: каждая последующая частица перезаписывает предыдущую
                by_mid[mid] = row
            else:
                no_id_rows.append(row)
    yield from by_mid.values()
    yield from no_id_rows


def _diagnose(projects_dir: Optional[Path] = None) -> dict:
    """Диагностика: сколько файлов, сколько строк, сколько усваивается.

    Используется в /rate-limit/usage/diag и в CLI-проверке. Помогает
    отличить «папка пустая» от «файлы есть но usage не находится».
    """
    pdir = projects_dir or default_projects_dir()
    out: dict = {
        "projects_dir": str(pdir),
        "exists": pdir.exists(),
        "is_dir": pdir.is_dir() if pdir.exists() else False,
        "n_jsonl": 0,
        "n_assistant_rows": 0,
        "n_unique_msgs": 0,
        "n_no_id": 0,
        "newest_file": None,
        "newest_mtime": None,
    }
    if not pdir.exists() or not pdir.is_dir():
        return out
    seen_ids: set[str] = set()
    newest = (None, 0.0)
    for f in pdir.rglob("*.jsonl"):
        if not f.is_file():
            continue
        out["n_jsonl"] += 1
        try:
            mt = f.stat().st_mtime
            if mt > newest[1]:
                newest = (str(f), mt)
        except OSError:
            pass
        for obj in _iter_jsonl(f):
            if obj.get("type") != "assistant":
                continue
            msg = obj.get("message") or {}
            if not (msg.get("usage") or {}):
                continue
            out["n_assistant_rows"] += 1
            mid = msg.get("id") or ""
            if mid:
                seen_ids.add(mid)
            else:
                out["n_no_id"] += 1
    out["n_unique_msgs"] = len(seen_ids)
    if newest[0]:
        out["newest_file"] = newest[0]
        out["newest_mtime"] = newest[1]
    return out


# CLI: `python -m helm_core.services.claude_local_usage` - быстрая проверка.
if __name__ == "__main__":
    import sys
    import json as _json
    pd = Path(sys.argv[1]) if len(sys.argv) > 1 else default_projects_dir()
    diag = _diagnose(pd)
    print("=== diagnose ===")
    print(_json.dumps(diag, indent=2, default=str))
    s = summary(projects_dir=pd)
    print("\n=== summary ===")
    print(_json.dumps(s, indent=2, default=str))


# ── Агрегаторы ──────────────────────────────────────────────────
@dataclass
class Aggregate:
    msgs: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_create: int = 0
    cost_usd: float = 0.0
    by_model: dict[str, dict] = field(default_factory=dict)
    first_ts: Optional[float] = None
    last_ts: Optional[float] = None

    def add(self, r: UsageRow) -> None:
        self.msgs += 1
        self.input_tokens += r.input_tokens
        self.output_tokens += r.output_tokens
        self.cache_read += r.cache_read
        self.cache_create += r.cache_create
        c = r.cost_usd
        self.cost_usd += c
        m = self.by_model.setdefault(_model_key(r.model), {
            "msgs": 0, "input": 0, "output": 0,
            "cache_read": 0, "cache_create": 0, "cost_usd": 0.0,
        })
        m["msgs"] += 1
        m["input"] += r.input_tokens
        m["output"] += r.output_tokens
        m["cache_read"] += r.cache_read
        m["cache_create"] += r.cache_create
        m["cost_usd"] += c
        if self.first_ts is None or (r.ts and r.ts < self.first_ts):
            self.first_ts = r.ts or self.first_ts
        if self.last_ts is None or (r.ts and r.ts > (self.last_ts or 0)):
            self.last_ts = r.ts


def aggregate(rows: Iterable[UsageRow]) -> Aggregate:
    a = Aggregate()
    for r in rows:
        a.add(r)
    return a


# ── Главное публичное API ─────────────────────────────────────
def summary(*, now: Optional[float] = None,
            projects_dir: Optional[Path] = None,
            budget_usd: Optional[float] = None) -> dict:
    """Полная сводка для эндпоинта.

    Возвращает поля:
      * percent              - % использования текущего 5h-окна
      * used_usd             - USD-equivalent за окно
      * budget_usd           - настроенный бюджет окна
      * window_start         - epoch (когда окно стартовало; None если пусто)
      * window_ends_at       - epoch (когда сбросится; None если окно пустое)
      * reset_in_sec         - секунд до сброса (0 если окно пустое)
      * msgs_in_window       - кол-во assistant-ответов за окно
      * by_model             - разбивка по моделям
      * today / week / total - справочные агрегаты
      * source               - 'claude_projects'
    """
    now = now or time.time()
    pdir = projects_dir or default_projects_dir()
    if budget_usd is None or budget_usd <= 0:
        budget_usd = DEFAULT_PRO_BUDGET_USD

    if not pdir.exists():
        return {
            "percent": 0,
            "used_usd": 0.0,
            "budget_usd": budget_usd,
            "window_start": None,
            "window_ends_at": None,
            "reset_in_sec": 0,
            "msgs_in_window": 0,
            "by_model": {},
            "today": {"msgs": 0, "cost_usd": 0.0},
            "week":  {"msgs": 0, "cost_usd": 0.0},
            "total": {"msgs": 0, "cost_usd": 0.0},
            "source": "claude_projects",
            "projects_dir": str(pdir),
            "available": False,
        }

    # Один проход по всем файлам - собираем все строки в память (их обычно <10k).
    all_rows: list[UsageRow] = list(walk_rows(pdir))

    win_cutoff = now - WINDOW_SECONDS
    today_start = dt.datetime.fromtimestamp(now).replace(
        hour=0, minute=0, second=0, microsecond=0
    ).timestamp()
    week_cutoff = now - 7 * 86400

    win_rows = [r for r in all_rows if r.ts and r.ts >= win_cutoff]
    today_rows = [r for r in all_rows if r.ts and r.ts >= today_start]
    week_rows = [r for r in all_rows if r.ts and r.ts >= week_cutoff]

    win_agg = aggregate(win_rows)
    today_agg = aggregate(today_rows)
    week_agg = aggregate(week_rows)
    total_agg = aggregate(all_rows)

    # Окно: стартует на самом раннем сообщении в последних 5 часах.
    if win_agg.first_ts:
        window_start = win_agg.first_ts
        window_ends_at = window_start + WINDOW_SECONDS
        reset_in_sec = int(max(0, window_ends_at - now))
    else:
        window_start = None
        window_ends_at = None
        reset_in_sec = 0

    pct = int(round(win_agg.cost_usd / budget_usd * 100)) if budget_usd > 0 else 0
    pct = max(0, min(999, pct))

    return {
        "percent": pct,
        "used_usd": round(win_agg.cost_usd, 4),
        "budget_usd": round(budget_usd, 4),
        "window_start": window_start,
        "window_ends_at": window_ends_at,
        "reset_in_sec": reset_in_sec,
        "msgs_in_window": win_agg.msgs,
        "input_tokens": win_agg.input_tokens,
        "output_tokens": win_agg.output_tokens,
        "cache_read_tokens": win_agg.cache_read,
        "cache_create_tokens": win_agg.cache_create,
        "by_model": win_agg.by_model,
        "today": {"msgs": today_agg.msgs, "cost_usd": round(today_agg.cost_usd, 4)},
        "week":  {"msgs": week_agg.msgs,  "cost_usd": round(week_agg.cost_usd, 4)},
        "total": {"msgs": total_agg.msgs, "cost_usd": round(total_agg.cost_usd, 4)},
        "source": "claude_projects",
        "projects_dir": str(pdir),
        "available": True,
    }
