"""/claude-usage - subscription usage from claude.ai/settings/usage.

Data is pushed here by the Ivan HUD browser extension, which parses
the claude.ai/settings/usage page in the background every 5/15 min.

GET  /claude-usage  - return last known data (or {"ok": false})
POST /claude-usage  - store new data from extension
"""
from __future__ import annotations

import datetime as dt
import json

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional

from helm_core.config import DATA_DIR

router = APIRouter(tags=["claude_usage"])

_FILE = DATA_DIR / "claude_usage.json"


class UsagePayload(BaseModel):
    session: Optional[int] = None
    sessionReset: Optional[str] = None
    allModels: Optional[int] = None
    sonnet: Optional[int] = None
    design: Optional[int] = None
    weeklyReset: Optional[str] = None


@router.get("/claude-usage")
def get_usage() -> dict:
    if not _FILE.exists():
        return {"ok": False, "reason": "no_data"}
    try:
        data = json.loads(_FILE.read_text("utf-8"))
        return {"ok": True, **data}
    except Exception:
        return {"ok": False, "reason": "corrupt_data"}


@router.post("/claude-usage")
def post_usage(body: UsagePayload) -> dict:
    payload = body.model_dump(exclude_none=True)
    if not payload:
        return {"ok": False, "reason": "empty"}
    payload["updatedAt"] = dt.datetime.utcnow().isoformat() + "Z"
    _FILE.write_text(json.dumps(payload), "utf-8")
    return {"ok": True}


@router.delete("/claude-usage")
def delete_usage() -> dict:
    if _FILE.exists():
        _FILE.unlink()
    return {"ok": True}
