"""/profiles — list built-in limit presets and apply them in one shot."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from helm_core import profiles
from helm_core.events import log_event
from helm_core.models import ProfileApply

router = APIRouter(tags=["profiles"])


@router.get("/profiles")
def list_profiles() -> list[dict]:
    return profiles.describe()


@router.post("/profiles/apply")
async def apply_profile(body: ProfileApply) -> dict:
    try:
        result = profiles.apply(body.profile)
    except ValueError as e:
        raise HTTPException(400, str(e))
    await log_event(None, None, "profile.applied", result)
    return {"ok": True, **result}
