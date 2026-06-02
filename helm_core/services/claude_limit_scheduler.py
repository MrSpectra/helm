"""Background scheduler: Claude rate-limit reset notifications.

Reads state from the bot's data/claude_limit.json (shared file).
Falls back to fixed-slot schedule if no limit hit is recorded.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import time
from pathlib import Path

from helm_core.config import BOT_DIR as _BOT_DIR  # override via HELM_BOT_DIR
from helm_core.events import log_event
from helm_core.services.tg_alert import send_tg_alert

_BOT_LIMIT_FILE = _BOT_DIR / "data" / "claude_limit.json"
_WINDOW = 5 * 3600
_CHECK_INTERVAL = 60
_FALLBACK_HOURS = (3, 8, 13, 18, 23)


def _read_reset_epoch() -> float | None:
    if not _BOT_LIMIT_FILE.exists():
        return None
    try:
        state = json.loads(_BOT_LIMIT_FILE.read_text(encoding="utf-8"))
        return float(state["hit_at"]) + _WINDOW
    except Exception:
        return None


def _next_fallback_slot() -> float:
    now = dt.datetime.now()
    today = now.date()
    for h in _FALLBACK_HOURS:
        t = dt.datetime.combine(today, dt.time(h, 0))
        if t > now:
            return t.timestamp()
    return dt.datetime.combine(
        today + dt.timedelta(days=1),
        dt.time(_FALLBACK_HOURS[0], 0)
    ).timestamp()


async def claude_limit_scheduler() -> None:
    """Lifespan task: notify when Claude limit resets."""
    _notified_reset: float | None = None

    while True:
        try:
            reset_epoch = _read_reset_epoch()
            now = time.time()

            if reset_epoch and now >= reset_epoch:
                if _notified_reset != reset_epoch:
                    _notified_reset = reset_epoch
                    hhmm = dt.datetime.fromtimestamp(reset_epoch).strftime("%H:%M")
                    msg = (
                        f"✅ <b>Лимит Claude сброшен!</b>  [{hhmm}]\n"
                        f"5-часовое окно закрылось - можно продолжать задачи."
                    )
                    await asyncio.to_thread(send_tg_alert, msg)
                    await log_event(None, None, "rate_limit.real_reset",
                                    {"reset_at": hhmm})
                await asyncio.sleep(_CHECK_INTERVAL)
                continue

            if reset_epoch:
                await asyncio.sleep(_CHECK_INTERVAL)
                continue

            next_slot = _next_fallback_slot()
            wait = max(1.0, next_slot - now)
            await asyncio.sleep(min(wait, _CHECK_INTERVAL))

        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[claude_limit_scheduler] error: {e}")
            await asyncio.sleep(60)
