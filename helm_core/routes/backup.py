"""/backup/now, /backup/list, /backup/restore."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException

from helm_core.config import BACKUP_DIR
from helm_core.services.backup import do_backup, restore_from

router = APIRouter(tags=["backup"])


@router.post("/backup/now")
async def backup_now() -> dict:
    dest = await asyncio.to_thread(do_backup)
    return {"ok": True, "path": str(dest)}


@router.get("/backup/list")
def backup_list() -> list[dict]:
    files = sorted(
        BACKUP_DIR.glob("helm-*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [
        {"name": p.name, "size": p.stat().st_size, "mtime": p.stat().st_mtime}
        for p in files
    ]


@router.post("/backup/restore")
async def backup_restore(body: dict) -> dict:
    """Restore DB from a named backup. Body: ``{"name": "helm-YYYYMMDD-HH.db"}``."""
    name = body.get("name", "")
    src = BACKUP_DIR / name
    if not src.exists() or not name.startswith("helm-") or ".." in name:
        raise HTTPException(400, "backup not found or invalid name")
    await asyncio.to_thread(restore_from, name)
    return {"ok": True, "restored": name}
