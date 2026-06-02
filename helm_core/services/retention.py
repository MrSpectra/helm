"""Daily cleanup of the ``activity`` table to keep the DB slim.

Retention period is read from the settings store on every tick.
"""
from __future__ import annotations

import asyncio
import time

from helm_core import settings_store
from helm_core.db import db


async def activity_retention_loop() -> None:
    """Once a day, drop activity rows older than ``activity_retention_days``."""
    while True:
        await asyncio.sleep(86400)
        days = int(settings_store.get("activity_retention_days") or 30)
        cutoff = time.time() - days * 86400
        try:
            with db() as conn:
                res = conn.execute(
                    "DELETE FROM activity WHERE timestamp < ?", (cutoff,)
                )
            if res.rowcount:
                print(
                    f"[activity] retention: deleted {res.rowcount} rows "
                    f"older than {days}d"
                )
        except Exception as e:  # noqa: BLE001
            print(f"[activity] retention error: {e}")
