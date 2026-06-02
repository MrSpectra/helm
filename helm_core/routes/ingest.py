"""/ingest - text → tasks (sync) and /ingest/async + /ingest/batch/{id} (async).

Sync path  (``POST /ingest``):
    Decomposes text synchronously; uses Batch API internally when an Anthropic
    key is available but still waits for the result before returning.

Async path (``POST /ingest/async`` + ``GET /ingest/batch/{job_id}``):
    Submits the smart-decompose step as a Batch API job and returns immediately
    with a ``job_id``.  The caller polls ``GET /ingest/batch/{job_id}`` until
    ``status`` is ``"done"`` or ``"failed"``.  The batch_watcher background task
    processes results and creates the tasks automatically.
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from helm_core.models import IngestIn
from helm_core.services.ingest import _ensure_project, do_ingest

router = APIRouter(tags=["ingest"])


# ── Sync ingest (existing) ────────────────────────────────────────────────


@router.post("/ingest")
async def ingest_text(body: IngestIn) -> dict:
    """Accept free text → split into tasks → save."""
    return await do_ingest(
        body.project_id,
        body.project_name,
        body.text,
        body.default_priority,
        body.default_mode,
        smart_split=bool(body.smart_split),
    )


# ── Async ingest (Batch API) ──────────────────────────────────────────────


class AsyncIngestIn(BaseModel):
    text: str
    project_id: Optional[int] = None
    project_name: Optional[str] = None
    default_priority: int = 3
    default_mode: str = "hybrid"


@router.post("/ingest/async")
async def ingest_async(body: AsyncIngestIn) -> dict:
    """Submit smart-decompose as a Batch API job; return immediately.

    Returns ``{"job_id": N, "batch_id": "msgbatch_...", "status": "pending"}``.
    Poll ``GET /ingest/batch/{job_id}`` to retrieve results.

    Requires ``ANTHROPIC_API_KEY`` / ``anthropic_key`` setting.  Returns 503
    if the Batch API is unavailable.
    """
    from helm_core.services.batch_client import BatchClient
    from helm_core.services.batch_watcher import create_batch_job
    from helm_core.services.smart_ingest import _PROMPT

    client = BatchClient()
    if not client.available:
        raise HTTPException(
            503,
            "Batch API unavailable: anthropic_key not configured. "
            "Use POST /ingest with smart_split=true instead.",
        )

    request_id = f"ingest-async-{uuid.uuid4().hex[:12]}"
    prompt = _PROMPT.replace("{TEXT}", body.text[:8000])

    import asyncio

    batch_id = await asyncio.get_event_loop().run_in_executor(
        None,
        lambda: client.create([
            {
                "custom_id": request_id,
                "params": {
                    "model": "claude-haiku-4-5-20251001",
                    "max_tokens": 4096,
                    "messages": [{"role": "user", "content": prompt}],
                },
            }
        ]),
    )
    if batch_id is None:
        raise HTTPException(502, "Failed to submit batch request to Anthropic API.")

    payload = {
        "text": body.text,
        "project_id": body.project_id,
        "project_name": body.project_name,
        "default_priority": body.default_priority,
        "default_mode": body.default_mode,
    }
    job_id = create_batch_job(
        anthropic_batch_id=batch_id,
        request_id=request_id,
        job_type="ingest",
        payload=payload,
    )

    return {"job_id": job_id, "batch_id": batch_id, "status": "pending"}


@router.get("/ingest/batch/{job_id}")
async def ingest_batch_status(job_id: int) -> dict:
    """Poll the status of an async ingest job.

    Returns the job row including ``status``, ``result_json`` (when done),
    and ``error`` (when failed).

    Status values:
    * ``pending``    - submitted, not yet picked up by Anthropic
    * ``processing`` - Anthropic is working on it
    * ``done``       - tasks created; ``result_json`` contains ``{created, total, project_id}``
    * ``failed``     - something went wrong; ``error`` has details
    """
    from helm_core.services.batch_watcher import get_batch_job

    job = get_batch_job(job_id)
    if job is None:
        raise HTTPException(404, "batch job not found")

    result = None
    if job.get("result_json"):
        try:
            result = json.loads(job["result_json"])
        except Exception:
            result = None

    return {
        "job_id": job["id"],
        "batch_id": job["anthropic_batch_id"],
        "status": job["status"],
        "job_type": job["job_type"],
        "result": result,
        "error": job.get("error"),
        "created_at": job["created_at"],
        "completed_at": job.get("completed_at"),
    }


@router.get("/ingest/batch/{job_id}/poll")
async def ingest_batch_poll(job_id: int) -> dict:
    """Manually trigger a poll for a specific batch job (useful for testing).

    Checks Anthropic immediately and processes the result if ready.
    Returns the updated job status.
    """
    from helm_core.services.batch_client import BatchClient
    from helm_core.services.batch_watcher import (
        _process_ingest_result,
        _update_job,
        get_batch_job,
    )

    job = get_batch_job(job_id)
    if job is None:
        raise HTTPException(404, "batch job not found")
    if job["status"] in ("done", "failed"):
        return {"job_id": job_id, "status": job["status"], "message": "already completed"}

    client = BatchClient()
    if not client.available:
        raise HTTPException(503, "anthropic_key not configured")

    import asyncio

    status, results = await asyncio.get_event_loop().run_in_executor(
        None, lambda: client.poll(job["anthropic_batch_id"])
    )

    if status == "processing":
        _update_job(job_id, status="processing")
        return {"job_id": job_id, "status": "processing", "message": "still processing"}

    if status == "error":
        _update_job(job_id, status="failed", error="poll error")
        return {"job_id": job_id, "status": "failed", "message": "poll error"}

    # status == "ended"
    result_map = {r["custom_id"]: r for r in results}
    r = result_map.get(job["request_id"])
    if r is None:
        _update_job(job_id, status="failed", error="request_id not in results")
        return {"job_id": job_id, "status": "failed", "message": "request_id not found"}

    if r["error"]:
        _update_job(job_id, status="failed", error=r["error"][:500])
        return {"job_id": job_id, "status": "failed", "error": r["error"]}

    try:
        _process_ingest_result(job, r["content"] or "")
    except Exception as exc:
        _update_job(job_id, status="failed", error=str(exc)[:500])
        return {"job_id": job_id, "status": "failed", "error": str(exc)}

    updated = get_batch_job(job_id)
    result_data = None
    if updated and updated.get("result_json"):
        try:
            result_data = json.loads(updated["result_json"])
        except Exception:
            pass

    return {"job_id": job_id, "status": "done", "result": result_data}
