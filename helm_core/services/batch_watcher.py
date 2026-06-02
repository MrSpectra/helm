"""Background poller for Anthropic Batch API jobs.

Polls the ``batch_jobs`` table every POLL_INTERVAL seconds and processes
completed batches.  Two job types are supported:

* ``ingest``  - smart-decompose results; creates tasks when done.
* ``improve`` - project-analysis results; saves suggestions to improve_runs.

Started as an asyncio task in ``helm_core.app.lifespan``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Optional

from helm_core.db import db
from helm_core.events import log_event

log = logging.getLogger(__name__)

POLL_INTERVAL = 30  # seconds between DB checks


# ── DB helpers ────────────────────────────────────────────────────────────


def create_batch_job(
    anthropic_batch_id: str,
    request_id: str,
    job_type: str,
    payload: dict,
    ref_id: Optional[int] = None,
) -> int:
    """Insert a new batch_job row and return its id."""
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO batch_jobs("
            "anthropic_batch_id, request_id, job_type, status, ref_id, payload_json, created_at"
            ") VALUES (?,?,?,?,?,?,?)",
            (
                anthropic_batch_id,
                request_id,
                job_type,
                "pending",
                ref_id,
                json.dumps(payload),
                time.time(),
            ),
        )
        return int(cur.lastrowid)


def get_batch_job(job_id: int) -> Optional[dict]:
    with db() as conn:
        row = conn.execute("SELECT * FROM batch_jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def _pending_jobs() -> list[dict]:
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM batch_jobs WHERE status IN ('pending','processing') ORDER BY created_at ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def _update_job(job_id: int, **fields) -> None:
    if "status" in fields and fields["status"] in ("done", "failed"):
        fields.setdefault("completed_at", time.time())
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE batch_jobs SET {sets} WHERE id=?", (*fields.values(), job_id))


# ── Result processors ─────────────────────────────────────────────────────


def _process_ingest_result(job: dict, content: str) -> None:
    """Parse smart-decompose JSON and create tasks for the stored ingest payload."""
    from helm_core.services.smart_ingest import _parse_json, _sanitize_tasks
    from helm_core.services.ingest import _ensure_project, _insert_tasks_sync

    payload = json.loads(job.get("payload_json") or "{}")
    parsed = _parse_json(content)
    if not parsed or not isinstance(parsed, dict):
        raise ValueError("malformed JSON from batch result")

    raw_tasks = parsed.get("tasks") or []
    clean_tasks = _sanitize_tasks(raw_tasks)
    if not clean_tasks:
        raise ValueError("no valid tasks parsed from batch result")

    project_name = parsed.get("project_name") or payload.get("project_name") or None
    if project_name:
        project_name = str(project_name).strip()[:60] or None

    pid, _created, _pname = _ensure_project(
        payload.get("project_id"),
        project_name or payload.get("project_name"),
        payload.get("text", ""),
    )
    chunks = [
        {
            "title": t.get("title"),
            "desc": t.get("desc", ""),
            "prio": t.get("prio", payload.get("default_priority", 3)),
        }
        for t in clean_tasks
    ]
    created = _insert_tasks_sync(
        pid, chunks,
        payload.get("default_priority", 3),
        payload.get("default_mode", "hybrid"),
    )
    result = {
        "created": created,
        "total": len(created),
        "project_id": pid,
        "smart_used": True,
    }
    _update_job(job["id"], status="done", result_json=json.dumps(result))


def _process_improve_result(job: dict, content: str) -> None:
    """Parse project-analysis JSON and save suggestions to the improve_run."""
    from helm_core.services import auto_improve

    run_id = job.get("ref_id")
    if run_id is None:
        raise ValueError("improve batch job missing ref_id (run_id)")

    parsed = auto_improve.parse_suggestions(content)
    if not parsed.get("all"):
        auto_improve.update_run(run_id, status="failed", error="batch: no suggestions parsed")
        _update_job(job["id"], status="failed", error="no suggestions parsed")
        return

    with db() as conn:
        run_row = conn.execute("SELECT * FROM improve_runs WHERE id=?", (run_id,)).fetchone()
    if not run_row:
        raise ValueError(f"improve_run {run_id} not found")
    run_row = dict(run_row)

    with db() as conn:
        proj = conn.execute(
            "SELECT id FROM projects WHERE id=? AND deleted_at IS NULL",
            (run_row["project_id"],),
        ).fetchone()
    if not proj:
        auto_improve.update_run(run_id, status="failed", error="project not found")
        raise ValueError("project not found for improve run")

    auto_improve.save_suggestions(run_id, run_row["project_id"], parsed, content)

    mode = run_row.get("mode", "controlled")
    if mode == "auto":
        n = auto_improve.auto_approve_picked(run_id)
        task_ids = auto_improve.convert_approved_to_tasks(run_row["project_id"], run_id)
        auto_improve.update_run(run_id, status="done")
        asyncio.get_event_loop().create_task(
            log_event(run_row["project_id"], None, "improve.cycle_applied", {
                "run_id": run_id, "approved": n, "tasks_created": len(task_ids),
                "via": "batch",
            })
        )
    else:
        auto_improve.update_run(run_id, status="awaiting_review")
        asyncio.get_event_loop().create_task(
            log_event(run_row["project_id"], None, "improve.cycle_proposed", {
                "run_id": run_id,
                "generated": len(parsed["all"]),
                "picked": len(parsed.get("picked_indices") or []),
                "via": "batch",
            })
        )

    result_summary = {"run_id": run_id, "generated": len(parsed["all"])}
    _update_job(job["id"], status="done", result_json=json.dumps(result_summary))


# ── Main watcher loop ─────────────────────────────────────────────────────


async def batch_watcher() -> None:
    """Periodically poll pending batch_jobs and process completed ones."""
    from helm_core.services.batch_client import BatchClient

    log.info("batch_watcher: started (interval=%ds)", POLL_INTERVAL)
    while True:
        await asyncio.sleep(POLL_INTERVAL)
        try:
            await _tick()
        except Exception as exc:  # noqa: BLE001
            log.warning("batch_watcher tick error: %s", exc)


async def _tick() -> None:
    from helm_core.services.batch_client import BatchClient

    jobs = _pending_jobs()
    if not jobs:
        return

    client = BatchClient()
    if not client.available:
        return

    # Group jobs by anthropic_batch_id to avoid duplicate poll calls.
    by_batch: dict[str, list[dict]] = {}
    for job in jobs:
        bid = job["anthropic_batch_id"]
        by_batch.setdefault(bid, []).append(job)

    for batch_id, batch_jobs in by_batch.items():
        try:
            status, results = await asyncio.get_event_loop().run_in_executor(
                None, lambda b=batch_id: client.poll(b)
            )
        except Exception as exc:
            log.warning("batch_watcher poll %s failed: %s", batch_id, exc)
            continue

        if status == "processing":
            for job in batch_jobs:
                if job["status"] == "pending":
                    _update_job(job["id"], status="processing")
            continue

        if status == "error":
            for job in batch_jobs:
                _update_job(job["id"], status="failed", error="batch poll error")
            continue

        # status == "ended" - match results to jobs by custom_id / request_id
        result_map = {r["custom_id"]: r for r in results}
        for job in batch_jobs:
            result = result_map.get(job["request_id"])
            if result is None:
                log.warning("batch_watcher: no result for request_id=%s", job["request_id"])
                _update_job(job["id"], status="failed", error="result not found in batch")
                continue
            if result["error"]:
                _update_job(job["id"], status="failed", error=result["error"][:500])
                continue
            content = result["content"] or ""
            try:
                jtype = job["job_type"]
                if jtype == "ingest":
                    _process_ingest_result(job, content)
                elif jtype == "improve":
                    _process_improve_result(job, content)
                else:
                    log.warning("batch_watcher: unknown job_type=%s", jtype)
                    _update_job(job["id"], status="failed", error=f"unknown job_type={jtype}")
            except Exception as exc:
                log.warning("batch_watcher process job %s failed: %s", job["id"], exc)
                _update_job(job["id"], status="failed", error=str(exc)[:500])
