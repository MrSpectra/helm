"""/metrics — Prometheus-compatible text exposition."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from helm_core.db import db

router = APIRouter(tags=["metrics"])


@router.get("/metrics")
def prometheus_metrics():
    with db() as conn:
        status_rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM tasks GROUP BY status"
        ).fetchall()
        queue_size = conn.execute(
            "SELECT COUNT(*) AS n FROM tasks WHERE status IN ('backlog','queued')"
        ).fetchone()["n"]
        avg_row = conn.execute(
            "SELECT AVG(completed_at - started_at) AS a FROM tasks "
            "WHERE status='done' AND completed_at IS NOT NULL "
            "AND started_at IS NOT NULL"
        ).fetchone()
        avg_exec = avg_row["a"] or 0
        commit_count = conn.execute(
            "SELECT COUNT(*) AS n FROM commits"
        ).fetchone()["n"]
        session_count = conn.execute(
            "SELECT COUNT(*) AS n FROM sessions"
        ).fetchone()["n"]

    lines = [
        "# HELP helm_tasks_total Total tasks per status",
        "# TYPE helm_tasks_total gauge",
    ]
    for r in status_rows:
        lines.append(f'helm_tasks_total{{status="{r["status"]}"}} {r["n"]}')
    lines += [
        "# HELP helm_queue_size Tasks waiting (backlog+queued)",
        "# TYPE helm_queue_size gauge",
        f"helm_queue_size {queue_size}",
        "# HELP helm_task_avg_seconds Average task execution time in seconds",
        "# TYPE helm_task_avg_seconds gauge",
        f"helm_task_avg_seconds {avg_exec:.2f}",
        "# HELP helm_commits_total Total commits recorded",
        "# TYPE helm_commits_total counter",
        f"helm_commits_total {commit_count}",
        "# HELP helm_sessions_total Total sessions",
        "# TYPE helm_sessions_total counter",
        f"helm_sessions_total {session_count}",
    ]
    return PlainTextResponse(
        "\n".join(lines) + "\n", media_type="text/plain; version=0.0.4"
    )
