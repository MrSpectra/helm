"""/directives — ad-hoc instructions the loop surfaces on the next iteration."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException

from helm_core import directives
from helm_core.events import log_event
from helm_core.models import DirectiveIn, DirectiveUpdate

router = APIRouter(tags=["directives"])


@router.get("/directives")
def list_directives(
    project_id: Optional[int] = None,
    include_consumed: bool = False,
    include_dismissed: bool = False,
    include_global: bool = True,
) -> list[dict]:
    return directives.list_directives(
        project_id=project_id,
        include_consumed=include_consumed,
        include_dismissed=include_dismissed,
        include_global=include_global,
    )


@router.post("/directives")
async def create_directive(body: DirectiveIn) -> dict:
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "text required")
    d = directives.create(
        text=text,
        project_id=body.project_id,
        priority=body.priority or "steer",
        ttl_seconds=body.ttl_seconds,
    )
    await log_event(
        body.project_id,
        None,
        "directive.created",
        {"id": d.get("id"), "priority": d.get("priority"), "text": text[:120]},
    )
    return d


@router.get("/directives/{did}")
def get_directive(did: int) -> dict:
    d = directives.get(did)
    if not d:
        raise HTTPException(404, "directive not found")
    return d


@router.patch("/directives/{did}")
async def update_directive(did: int, u: DirectiveUpdate) -> dict:
    fields = {k: v for k, v in u.model_dump().items() if v is not None}
    d = directives.update(did, fields)
    if not d:
        raise HTTPException(404, "directive not found")
    await log_event(
        d.get("project_id"), None, "directive.updated", {"id": did, **fields}
    )
    return d


@router.post("/directives/{did}/consume")
async def consume_directive(did: int) -> dict:
    d = directives.consume(did)
    if not d:
        raise HTTPException(404, "directive not found")
    await log_event(d.get("project_id"), None, "directive.consumed", {"id": did})
    return d


@router.post("/directives/{did}/dismiss")
async def dismiss_directive(did: int) -> dict:
    d = directives.dismiss(did)
    if not d:
        raise HTTPException(404, "directive not found")
    await log_event(d.get("project_id"), None, "directive.dismissed", {"id": did})
    return d


@router.delete("/directives/{did}")
async def delete_directive(did: int) -> dict:
    existing = directives.get(did)
    ok = directives.delete(did)
    if not ok:
        raise HTTPException(404, "directive not found")
    await log_event(
        (existing or {}).get("project_id"),
        None,
        "directive.deleted",
        {"id": did},
    )
    return {"ok": True}
