"""Auto-resume watchdog for Claude rate-limit.

Runs forever as a lifespan background task. Wakes up every
``rate_limit_check_interval_sec`` (min 60s) and calls ``rate_limit.sweep_expired``
to clear any active rows whose ``reset_at`` has passed. Each cleared row
publishes ``rate_limit.reset`` so the frontend re-queries state and the
worker pool picks up tasks on the very next iteration.

If ``reset_at`` is unknown, the watchdog retries every hour but doesn't
auto-clear — it'll wait for Claude to succeed on a manual run (cleared by
``claude_runner`` on any non-rate-limit exit).
"""
from __future__ import annotations

import asyncio
import time

from helm_core import rate_limit, settings_store
from helm_core.events import log_event


async def rate_limit_watcher() -> None:
    """Lifespan task: wake periodically and clear expired rate-limit rows."""
    while True:
        try:
            interval = max(60, int(settings_store.get("rate_limit_check_interval_sec") or 3600))
        except Exception:
            interval = 3600
        try:
            # 1. If an active row has a known reset_at, sleep until then
            #    (but not longer than `interval` — so the user can change
            #    settings mid-wait and we respect it).
            active = rate_limit.current()
            if active and active.get("reset_at"):
                wait = max(5, min(interval, int(active["reset_at"] - time.time()) + 2))
            else:
                wait = interval
            await asyncio.sleep(wait)

            cleared = rate_limit.sweep_expired()
            for row in cleared:
                await log_event(
                    None, None, "rate_limit.reset",
                    {
                        "id": row["id"],
                        "reset_at": row.get("reset_at"),
                        "reason": row.get("reason"),
                        "auto": True,
                    },
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[rate_limit_watcher] error: {e}")
            await asyncio.sleep(60)
