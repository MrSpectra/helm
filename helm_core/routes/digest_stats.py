"""/digest/today + /stats + /token-usage/dashboard - dashboard aggregates."""
from __future__ import annotations

import datetime as dt
import time
from typing import Any, Optional

from fastapi import APIRouter

from helm_core.db import db
from helm_core import rate_limit as rl
from helm_core import settings_store

router = APIRouter(tags=["stats"])


@router.get("/digest/today")
def digest_today() -> dict:
    """Yesterday's digest: done/failed per project + top 3 commits. Returns markdown + struct."""
    now = dt.datetime.now()
    day_start = dt.datetime(now.year, now.month, now.day).timestamp()
    day_ago = day_start - 86400
    with db() as conn:
        projects = conn.execute("SELECT id, name FROM projects").fetchall()
        top_commits = conn.execute(
            "SELECT c.sha, c.message, c.timestamp, p.name AS proj FROM commits c "
            "JOIN projects p ON p.id=c.project_id "
            "WHERE c.timestamp >= ? ORDER BY c.timestamp DESC LIMIT 3",
            (day_ago,),
        ).fetchall()
    lines = [f"# Helm Digest - {now.strftime('%Y-%m-%d')}\n"]
    total_done = total_failed = 0
    for proj in projects:
        with db() as conn:
            done = conn.execute(
                "SELECT COUNT(*) AS n FROM tasks "
                "WHERE project_id=? AND status='done' AND completed_at>=?",
                (proj["id"], day_ago),
            ).fetchone()["n"]
            failed = conn.execute(
                "SELECT COUNT(*) AS n FROM tasks "
                "WHERE project_id=? AND status='failed' AND completed_at>=?",
                (proj["id"], day_ago),
            ).fetchone()["n"]
        if done or failed:
            lines.append(f"**{proj['name']}**: ✅ {done} done, ❌ {failed} failed")
            total_done += done
            total_failed += failed
    if not any(l.startswith("**") for l in lines):
        lines.append("Вчера активности не было.")
    lines.append(f"\n**Итого**: ✅ {total_done} done, ❌ {total_failed} failed")
    if top_commits:
        lines.append("\n## Топ коммиты")
        for c in top_commits:
            lines.append(
                f"- `{c['sha'][:7]}` [{c['proj']}] {c['message'][:80]}"
            )
    markdown = "\n".join(lines)
    return {
        "markdown": markdown,
        "total_done": total_done,
        "total_failed": total_failed,
    }


@router.get("/stats/hourly")
def stats_hourly(project_id: Optional[int] = None) -> dict:
    """Per-hour task counts (done+failed) for last 24h - for sparkline charts."""
    since = time.time() - 86400
    args_done: list[Any] = [since]
    args_fail: list[Any] = [since]
    w = "completed_at >= ?"
    if project_id is not None:
        w += " AND project_id=?"
        args_done.append(project_id)
        args_fail.append(project_id)
    with db() as conn:
        done_rows = conn.execute(
            f"SELECT CAST((completed_at - ?) / 3600 AS INTEGER) AS bucket, COUNT(*) AS n "
            f"FROM tasks WHERE {w} AND status='done' GROUP BY bucket",
            [since, *args_done],
        ).fetchall()
        fail_rows = conn.execute(
            f"SELECT CAST((completed_at - ?) / 3600 AS INTEGER) AS bucket, COUNT(*) AS n "
            f"FROM tasks WHERE {w} AND status='failed' GROUP BY bucket",
            [since, *args_fail],
        ).fetchall()

    def series(rows):
        d = {int(r["bucket"]): r["n"] for r in rows}
        return [d.get(i, 0) for i in range(24)]

    return {"done_per_hour": series(done_rows), "failed_per_hour": series(fail_rows)}


@router.get("/stats")
def stats(project_id: Optional[int] = None, days: int = 14) -> dict:
    """Dashboard aggregates: per-day commits/tasks + grand totals."""
    since = time.time() - days * 86400
    args: list[Any] = [since]
    where = "timestamp >= ?"
    if project_id is not None:
        where += " AND project_id=?"
        args.append(project_id)

    with db() as conn:
        commits_day = conn.execute(
            f"SELECT CAST((timestamp - ?) / 86400 AS INTEGER) AS bucket, "
            f"COUNT(*) AS n FROM commits WHERE {where} GROUP BY bucket",
            [since, *args],
        ).fetchall()

        tw = "completed_at >= ? AND status='done'"
        ta: list[Any] = [since]
        if project_id is not None:
            tw += " AND project_id=?"
            ta.append(project_id)
        tasks_day = conn.execute(
            f"SELECT CAST((completed_at - ?) / 86400 AS INTEGER) AS bucket, "
            f"COUNT(*) AS n FROM tasks WHERE {tw} GROUP BY bucket",
            [since, *ta],
        ).fetchall()

        total_commits = conn.execute(
            f"SELECT COUNT(*) AS n FROM commits WHERE {where}",
            args,
        ).fetchone()["n"]
        total_tasks_done = conn.execute(
            f"SELECT COUNT(*) AS n FROM tasks WHERE {tw}",
            ta,
        ).fetchone()["n"]

        today_start = time.time() - 86400
        iters_today = conn.execute(
            "SELECT COUNT(*) AS n FROM events "
            "WHERE timestamp >= ? AND type IN ('iteration.started','task.started')",
            (today_start,),
        ).fetchone()["n"]
        tasks_done_today = conn.execute(
            "SELECT COUNT(*) AS n FROM tasks "
            "WHERE status='done' AND completed_at >= ?",
            (today_start,),
        ).fetchone()["n"]

    def series(rows, n):
        d = {int(r["bucket"]): r["n"] for r in rows}
        return [d.get(i, 0) for i in range(n)]

    return {
        "commits_per_day": series(commits_day, days),
        "tasks_per_day": series(tasks_day, days),
        "total_commits": int(total_commits or 0),
        "total_tasks_done": int(total_tasks_done or 0),
        "iterations_today": int(iters_today or 0),
        "tasks_done_today": int(tasks_done_today or 0),
        "days": days,
    }


@router.get("/token-usage/dashboard")
def token_usage_dashboard() -> dict:
    """Сводка по потреблению токенов + текущий rate-limit статус.

    Структура ответа (поля ожидает Telegram-бот):
      today/week/total: {input, output, cached, cost, runs}
      top5: [{task_id, title, cost}]
      rate_limit: {limited, reset_at, remaining_sec, percent, used_sessions,
                   plan_reset_at, is_overage, window_ends_at, reset_in_sec}
    """
    now = time.time()
    today_start = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    week_start = now - 7 * 86400

    def _agg(since: float) -> dict:
        try:
            with db() as conn:
                r = conn.execute(
                    "SELECT COALESCE(SUM(input_tokens),0) AS inp,"
                    " COALESCE(SUM(output_tokens),0) AS outp,"
                    " COALESCE(SUM(cached_tokens),0) AS cached,"
                    " COALESCE(SUM(cost_usd),0) AS cost,"
                    " COUNT(*) AS runs"
                    " FROM token_usage WHERE ts >= ?",
                    (since,),
                ).fetchone()
            return {
                "input": int(r["inp"] or 0),
                "output": int(r["outp"] or 0),
                "cached": int(r["cached"] or 0),
                "cost": round(float(r["cost"] or 0.0), 6),
                "runs": int(r["runs"] or 0),
            }
        except Exception:
            return {"input": 0, "output": 0, "cached": 0, "cost": 0.0, "runs": 0}

    def _top5() -> list:
        try:
            with db() as conn:
                rows = conn.execute(
                    "SELECT tu.task_id, t.title, COALESCE(SUM(tu.cost_usd),0) AS cost"
                    " FROM token_usage tu"
                    " LEFT JOIN tasks t ON t.id = tu.task_id"
                    " WHERE tu.task_id IS NOT NULL"
                    " GROUP BY tu.task_id ORDER BY cost DESC LIMIT 5"
                ).fetchall()
            return [
                {"task_id": r["task_id"], "title": r["title"] or f"Task #{r['task_id']}", "cost": round(float(r["cost"]), 6)}
                for r in rows
            ]
        except Exception:
            return []

    # ── Rate-limit state from Claude CLI events ──
    plan_reset_at: Optional[float] = None
    overage_reset_at: Optional[float] = None
    is_overage = False
    try:
        v = settings_store.get("plan_reset_at")
        if v:
            plan_reset_at = float(v)
        is_overage = settings_store.get("plan_is_overage") == "1"
        ov = settings_store.get("overage_reset_at")
        if ov:
            overage_reset_at = float(ov)
    except Exception:
        pass

    active = rl.current()
    remaining_sec = 0
    if active:
        ra = active.get("reset_at")
        remaining_sec = int(max(0, (ra or 0) - now)) if ra else 0

    return {
        "today": _agg(today_start),
        "week": _agg(week_start),
        "total": _agg(0),
        "rate_limit": {
            "limited": active is not None,
            "remaining_sec": remaining_sec,
            "reason": active.get("reason", "") if active else "",
            "plan_reset_at": plan_reset_at,
            "overage_reset_at": overage_reset_at,
            "is_overage": is_overage,
        },
    }


@router.get("/token-usage/by-feature")
def token_usage_by_feature(hours: int = 24) -> list:
    """Разбивка потребления токенов по skill_hint за последние N часов.

    Возвращает список: [{feature, input_tokens, output_tokens, cached_tokens, cost, runs}].
    Записи без task_id (нет skill_hint) группируются как 'unknown'.
    """
    since = time.time() - hours * 3600
    try:
        with db() as conn:
            rows = conn.execute(
                "SELECT COALESCE(t.skill_hint, 'unknown') AS feature,"
                " COALESCE(SUM(tu.input_tokens), 0) AS input_tokens,"
                " COALESCE(SUM(tu.output_tokens), 0) AS output_tokens,"
                " COALESCE(SUM(tu.cached_tokens), 0) AS cached_tokens,"
                " COALESCE(SUM(tu.cost_usd), 0) AS cost,"
                " COUNT(*) AS runs"
                " FROM token_usage tu"
                " LEFT JOIN tasks t ON t.id = tu.task_id"
                " WHERE tu.ts >= ?"
                " GROUP BY feature"
                " ORDER BY cost DESC",
                (since,),
            ).fetchall()
        return [
            {
                "feature": r["feature"],
                "input_tokens": int(r["input_tokens"]),
                "output_tokens": int(r["output_tokens"]),
                "cached_tokens": int(r["cached_tokens"]),
                "cost": round(float(r["cost"]), 6),
                "runs": int(r["runs"]),
            }
            for r in rows
        ]
    except Exception:
        return []