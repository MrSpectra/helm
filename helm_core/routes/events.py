"""/events POST + GET + /events/stream (SSE)."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Optional

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from helm_core.db import db
from helm_core.events import bus, log_event
from helm_core.models import EventIn

router = APIRouter(tags=["events"])


@router.post("/events")
async def post_event(e: EventIn) -> dict:
    await log_event(e.project_id, e.task_id, e.type, e.payload)
    return {"ok": True}


@router.get("/events")
def list_events(
    project_id: Optional[int] = None,
    limit: int = 100,
    since_ts: Optional[float] = None,
    types: Optional[str] = None,
    offset: int = 0,
) -> list[dict]:
    q = "SELECT * FROM events WHERE 1=1"
    args: list[Any] = []
    if project_id is not None:
        q += " AND project_id=?"
        args.append(project_id)
    if since_ts is not None:
        q += " AND timestamp>?"
        args.append(since_ts)
    if types:
        type_list = [t.strip() for t in types.split(",") if t.strip()]
        if type_list:
            placeholders = ",".join("?" * len(type_list))
            q += f" AND type IN ({placeholders})"
            args.extend(type_list)
    q += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    args.extend([limit, offset])
    with db() as conn:
        rows = conn.execute(q, args).fetchall()
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d["payload"])
            except Exception:
                pass
            out.append(d)
        return out


@router.get("/events/stream")
async def stream_events():
    q = await bus.subscribe()

    async def gen():
        try:
            yield f"data: {json.dumps({'type':'hello','ts':time.time()})}\n\n"
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream")
