"""/settings — typed key/value bag backed by the ``settings`` table.

GET returns all known keys with their typed values (secrets are masked).
PATCH accepts a typed ``SettingsUpdate`` model — only non-None fields are
persisted. GET /settings/schema exposes the registry so the UI can render a
form automatically when new knobs are added.
"""
from __future__ import annotations

from fastapi import APIRouter

from helm_core import settings_store
from helm_core.models import SettingsUpdate

router = APIRouter(tags=["settings"])


@router.get("/settings")
def get_settings(include_secrets: bool = False) -> dict:
    return settings_store.get_all(include_secrets=include_secrets)


@router.get("/settings/schema")
def get_schema() -> list[dict]:
    return settings_store.schema()


@router.patch("/settings")
async def update_settings(u: SettingsUpdate) -> dict:
    updates = {k: v for k, v in u.model_dump().items() if v is not None}
    for k, v in updates.items():
        settings_store.set(k, v)
    return {"ok": True, "updated": list(updates.keys())}
