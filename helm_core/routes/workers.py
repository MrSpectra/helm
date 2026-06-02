"""Worker pool status + control endpoints.

The embedded pool is started/stopped by the FastAPI lifespan — these
endpoints only expose *inspection* + *restart* for the UI. Sizing the pool
is done via ``PATCH /settings {max_parallel_tasks_global: N}`` followed by
``POST /pool/restart``.
"""
from __future__ import annotations

from fastapi import APIRouter

from helm_core.services.worker_pool import POOL

router = APIRouter(tags=["workers"])


@router.get("/workers")
def list_workers() -> dict:
    """Return current pool status: running flag, size, and per-slot state."""
    return POOL.status()


@router.post("/pool/restart")
async def restart_pool() -> dict:
    """Stop + start the pool. Picks up the latest settings (global cap, etc.)."""
    await POOL.stop()
    await POOL.start()
    return {"ok": True, **POOL.status()}


@router.post("/pool/stop")
async def stop_pool() -> dict:
    await POOL.stop()
    return {"ok": True, "running": False}


@router.post("/pool/start")
async def start_pool() -> dict:
    await POOL.start()
    return {"ok": True, **POOL.status()}
