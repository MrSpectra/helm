"""Claude rate-limit tracking + auto-resume.

Helm uses the Claude Code subscription (not API), which has usage quotas that
reset on a 5-hour rolling window. When Claude CLI returns a rate-limit error,
``helm_core.services.claude_runner`` detects it in stdout/stderr and calls
``record_hit(reset_at, raw)``. That writes a new row to ``rate_limit_state``
with ``cleared_at IS NULL`` — the row is considered "active".

While any active row exists, ``is_limited()`` returns True and
``control.is_allowed_to_start`` blocks all projects (unless the user set
``allow_over_limit = true``). A watchdog service (see
``services/rate_limit_watcher.py``) wakes up every
``rate_limit_check_interval_sec`` (default 3600 = 1h) and clears rows whose
``reset_at`` has passed, immediately resuming work.

Patterns detected in Claude CLI output:
  * ``rate_limit_error``
  * ``usage limit`` / ``usage_limit_reached``
  * ``Your limit will reset at ...`` (HH:MM format)
  * HTTP 429
  * ``reset at <ISO datetime>``

Design notes:
  * Rows are append-only — clearing = setting ``cleared_at = now()``, not
    deleting. That lets ``/rate-limit/history`` render a timeline.
  * If ``reset_at`` is unknown, the watchdog just retries every hour forever;
    eventually Claude succeeds and we clear on next successful run
    (see ``clear_if_active``).
"""
from __future__ import annotations

import datetime as dt
import re
import time
from typing import Optional

from helm_core.db import db


# ─── Detection patterns (case-insensitive) ────────────────────
_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"rate[_ ]limit[_ ]error", "rate_limit_error"),
    (r"rate[_ ]limit(ed)?", "rate_limited"),
    (r"usage[_ ]limit[_ ]reached", "usage_limit_reached"),
    (r"usage limit", "usage_limit"),
    (r"hit your usage limit", "usage_limit"),
    (r"\b429\b", "http_429"),
    (r"too many requests", "too_many_requests"),
    (r"anthropic[-_ ]ratelimit", "anthropic_ratelimit"),
    (r"quota[_ ]exceeded", "quota_exceeded"),
)

# Typical reset-time phrases we try to parse
_RESET_PATTERNS: tuple[str, ...] = (
    # "your limit will reset at 18:30"
    r"reset(?:s|ed)?\s+(?:at|on)?\s+(\d{1,2}):(\d{2})",
    # "limit resets in 3h 14m" / "in 90 minutes"
    r"reset[s]?\s+in\s+(\d+)\s*h(?:ours?)?\s*(?:(\d+)\s*m(?:in)?)?",
    r"reset[s]?\s+in\s+(\d+)\s*m(?:in(?:utes?)?)?",
    # ISO 2024-01-02T15:04:05Z
    r"reset[_ ]?at[\"']?\s*[:=]\s*[\"']?(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)",
)


def detect(text: str) -> Optional[dict]:
    """Scan log text for rate-limit markers. Return dict or None.

    Result keys:
      * ``reason`` — short tag like 'rate_limit_error'
      * ``reset_at`` — epoch seconds or None
      * ``raw`` — up to 500 chars of surrounding context
    """
    if not text:
        return None
    low = text.lower()
    hit_tag: Optional[str] = None
    hit_idx = -1
    for pat, tag in _PATTERNS:
        m = re.search(pat, low, flags=re.IGNORECASE)
        if m:
            hit_tag = tag
            hit_idx = m.start()
            break
    if hit_tag is None:
        return None
    # Take up to 500 chars around the match for context / reset parsing
    start = max(0, hit_idx - 150)
    end = min(len(text), hit_idx + 500)
    snippet = text[start:end]
    reset_at = _parse_reset(snippet)
    return {
        "reason": hit_tag,
        "reset_at": reset_at,
        "raw": snippet.strip()[:2000],
    }


def _parse_reset(text: str) -> Optional[float]:
    """Best-effort reset-time extraction. Returns epoch seconds or None."""
    now = time.time()
    # ISO
    m = re.search(_RESET_PATTERNS[3], text, flags=re.IGNORECASE)
    if m:
        iso = m.group(1).replace(" ", "T").rstrip("Z")
        try:
            t = dt.datetime.fromisoformat(iso)
            if t.tzinfo is None:
                # Assume local time if naive
                return t.timestamp()
            return t.timestamp()
        except ValueError:
            pass
    # "reset in Xh Ym"
    m = re.search(_RESET_PATTERNS[1], text, flags=re.IGNORECASE)
    if m:
        hours = int(m.group(1) or 0)
        mins = int(m.group(2) or 0)
        return now + hours * 3600 + mins * 60
    # "reset in X min"
    m = re.search(_RESET_PATTERNS[2], text, flags=re.IGNORECASE)
    if m:
        mins = int(m.group(1) or 0)
        return now + mins * 60
    # "reset at HH:MM" — assume next occurrence
    m = re.search(_RESET_PATTERNS[0], text, flags=re.IGNORECASE)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2))
        local = dt.datetime.now()
        target = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target.timestamp() <= now:
            target += dt.timedelta(days=1)
        return target.timestamp()
    return None


# ─── State ──────────────────────────────────────────────────
def record_hit(
    *,
    reset_at: Optional[float] = None,
    reason: str = "rate_limit",
    source: str = "claude",
    raw: str = "",
) -> dict:
    """Insert a new active row. If one is already active, update its reset_at/reason."""
    now = time.time()
    with db() as conn:
        existing = conn.execute(
            "SELECT id, reset_at, reason FROM rate_limit_state "
            "WHERE cleared_at IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if existing is not None:
            # Merge — prefer a known reset_at over None, keep the earliest
            new_reset = existing["reset_at"]
            if reset_at is not None:
                new_reset = (
                    min(new_reset, reset_at) if existing["reset_at"] is not None else reset_at
                )
            conn.execute(
                "UPDATE rate_limit_state SET reset_at=?, reason=?, raw=? WHERE id=?",
                (new_reset, reason, raw or existing["reason"], existing["id"]),
            )
            rid = existing["id"]
        else:
            cur = conn.execute(
                "INSERT INTO rate_limit_state(limited_at, reset_at, source, reason, raw) "
                "VALUES(?,?,?,?,?)",
                (now, reset_at, source, reason, raw),
            )
            rid = cur.lastrowid
        row = conn.execute(
            "SELECT * FROM rate_limit_state WHERE id=?", (rid,)
        ).fetchone()
    return dict(row) if row else {}


def current() -> Optional[dict]:
    """Return the currently active row (cleared_at IS NULL) or None."""
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM rate_limit_state WHERE cleared_at IS NULL "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(r) if r else None


def is_limited() -> bool:
    """Cheap check — is there an active row right now?"""
    return current() is not None


def clear_if_active(reason: str = "auto-cleared") -> Optional[dict]:
    """Mark the active row (if any) as cleared. Returns the cleared row or None."""
    now = time.time()
    with db() as conn:
        r = conn.execute(
            "SELECT id FROM rate_limit_state WHERE cleared_at IS NULL "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if r is None:
            return None
        conn.execute(
            "UPDATE rate_limit_state SET cleared_at=?, raw=raw||'\n[cleared] '||? WHERE id=?",
            (now, reason, r["id"]),
        )
        cleared = conn.execute(
            "SELECT * FROM rate_limit_state WHERE id=?", (r["id"],)
        ).fetchone()
    return dict(cleared) if cleared else None


def sweep_expired() -> list[dict]:
    """Clear any active rows whose reset_at has passed. Returns cleared rows."""
    now = time.time()
    cleared: list[dict] = []
    with db() as conn:
        rows = conn.execute(
            "SELECT id, reset_at FROM rate_limit_state "
            "WHERE cleared_at IS NULL AND reset_at IS NOT NULL AND reset_at <= ?",
            (now,),
        ).fetchall()
        for r in rows:
            conn.execute(
                "UPDATE rate_limit_state SET cleared_at=?, raw=raw||'\n[cleared] reset_at passed' WHERE id=?",
                (now, r["id"]),
            )
            full = conn.execute(
                "SELECT * FROM rate_limit_state WHERE id=?", (r["id"],)
            ).fetchone()
            if full:
                cleared.append(dict(full))
    return cleared


def history(limit: int = 50) -> list[dict]:
    """Recent rate-limit events (newest first)."""
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM rate_limit_state ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def gate() -> tuple[bool, str]:
    """Single entry point used by control.is_allowed_to_start.

    Returns (allowed, reason). Respects the ``allow_over_limit`` setting — if
    the user has opted to work over the limit, we return (True, "") even while
    a row is active.
    """
    from helm_core import settings_store

    if not settings_store.get("respect_rate_limits"):
        return True, ""
    if settings_store.get("allow_over_limit"):
        return True, ""
    active = current()
    if active is None:
        return True, ""
    reset_at = active.get("reset_at")
    if reset_at:
        remaining = int(max(0, reset_at - time.time()))
        hhmm = dt.datetime.fromtimestamp(reset_at).strftime("%H:%M")
        return False, f"rate-limit: ресет в {hhmm} (через {remaining // 60} мин)"
    return False, f"rate-limit активен ({active.get('reason','')}) — ждём ресета"
