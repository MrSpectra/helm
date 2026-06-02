"""/inbox/scan + /inbox/status."""
from __future__ import annotations

from fastapi import APIRouter

from helm_core.config import INBOX_DIR
from helm_core.services.inbox import HAS_WATCHDOG, INBOX_EXTS, scan_inbox_once

router = APIRouter(tags=["inbox"])


@router.post("/inbox/scan")
async def inbox_scan_now() -> dict:
    """Manual inbox scan (usually unneeded — watcher does it automatically)."""
    return {"processed": await scan_inbox_once()}


@router.get("/inbox/status")
def inbox_status() -> dict:
    return {
        "dir": str(INBOX_DIR),
        "watchdog": HAS_WATCHDOG,
        "pending": [
            p.name
            for p in INBOX_DIR.iterdir()
            if p.is_file() and p.suffix.lower() in INBOX_EXTS
        ],
    }
