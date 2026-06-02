"""In-process pub/sub for Server-Sent Events + durable log to the ``events`` table.

Every mutating endpoint should ``await log_event(...)`` so:
 * the dashboard sees live updates (SSE subscribers)
 * the timeline / audit trail is persisted in SQLite
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Optional

from helm_core.db import db


class EventBus:
    """Tiny fan-out bus. Backpressure: full queues silently drop."""

    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()

    async def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    async def publish(self, event: dict) -> None:
        for q in list(self._subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                # Slow subscriber — skip this event rather than block everyone.
                pass


bus = EventBus()


async def log_event(
    project_id: Optional[int],
    task_id: Optional[int],
    type_: str,
    payload: dict,
) -> None:
    """Persist event to SQLite and broadcast to SSE subscribers."""
    ts = time.time()
    with db() as conn:
        conn.execute(
            "INSERT INTO events(project_id, task_id, type, payload, timestamp) "
            "VALUES (?,?,?,?,?)",
            (project_id, task_id, type_, json.dumps(payload, ensure_ascii=False), ts),
        )
    await bus.publish(
        {
            "project_id": project_id,
            "task_id": task_id,
            "type": type_,
            "payload": payload,
            "ts": ts,
        }
    )
