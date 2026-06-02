"""/api/token-stats - reads Claude Code JSONL transcripts and returns usage stats.

Reads ~/.claude/projects/**/*.jsonl, extracts token counts per message,
returns aggregated stats. Compatible with nateherkai/token-dashboard data model.

GET  /api/token-stats         - aggregated totals + per-project breakdown
GET  /api/token-stats/launch  - start token-dashboard on port 8080 (background)
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

from fastapi import APIRouter

router = APIRouter(prefix="/api/token-stats", tags=["token_stats"])

import os

_PROJECTS_DIR = Path.home() / ".claude" / "projects"
# Optional external token-dashboard checkout; override via HELM_TOKEN_DASHBOARD_DIR.
_DASHBOARD_DIR = Path(os.environ.get("HELM_TOKEN_DASHBOARD_DIR", str(Path.home() / "token-dashboard")))
_DASHBOARD_PROC: subprocess.Popen | None = None


def _iter_jsonl_entries(projects_dir: Path):
    """Yield parsed JSON objects from all .jsonl files in projects dir."""
    for jsonl_file in projects_dir.rglob("*.jsonl"):
        try:
            for line in jsonl_file.read_text("utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line), jsonl_file
                except json.JSONDecodeError:
                    continue
        except OSError:
            continue


def _collect_stats() -> dict:
    totals = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_create_tokens": 0,
        "total_tokens": 0,
        "sessions": 0,
        "messages": 0,
    }
    projects: Dict[str, dict] = {}
    seen_sessions: set = set()

    for entry, path in _iter_jsonl_entries(_PROJECTS_DIR):
        # Project name from directory
        proj_name = path.parent.name

        # Extract usage from different entry shapes
        usage = None
        if "usage" in entry:
            usage = entry["usage"]
        elif "message" in entry and isinstance(entry["message"], dict):
            usage = entry["message"].get("usage")

        if usage is None:
            continue

        inp = usage.get("input_tokens", 0) or 0
        out = usage.get("output_tokens", 0) or 0
        cr  = usage.get("cache_read_input_tokens", 0) or 0
        cc  = usage.get("cache_creation_input_tokens", 0) or 0

        totals["input_tokens"]        += inp
        totals["output_tokens"]       += out
        totals["cache_read_tokens"]   += cr
        totals["cache_create_tokens"] += cc
        totals["total_tokens"]        += inp + out + cr + cc
        totals["messages"]            += 1

        session_id = entry.get("sessionId") or str(path)
        if session_id not in seen_sessions:
            seen_sessions.add(session_id)
            totals["sessions"] += 1

        if proj_name not in projects:
            projects[proj_name] = {
                "name": proj_name,
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_read_tokens": 0,
                "cache_create_tokens": 0,
                "total_tokens": 0,
                "messages": 0,
            }
        p = projects[proj_name]
        p["input_tokens"]        += inp
        p["output_tokens"]       += out
        p["cache_read_tokens"]   += cr
        p["cache_create_tokens"] += cc
        p["total_tokens"]        += inp + out + cr + cc
        p["messages"]            += 1

    # Sort projects by total tokens desc
    top_projects = sorted(projects.values(), key=lambda x: x["total_tokens"], reverse=True)[:10]

    # Cache efficiency
    total_input = totals["input_tokens"] + totals["cache_read_tokens"] + totals["cache_create_tokens"]
    cache_hit_rate = (
        round(totals["cache_read_tokens"] / total_input * 100, 1)
        if total_input > 0 else 0
    )

    return {
        "ok": True,
        **totals,
        "cache_hit_rate_pct": cache_hit_rate,
        "top_projects": top_projects,
        "projects_dir": str(_PROJECTS_DIR),
    }


@router.get("")
def get_token_stats() -> dict:
    """Aggregate token usage across all Claude Code sessions."""
    if not _PROJECTS_DIR.exists():
        return {"ok": False, "reason": "projects_dir_not_found", "path": str(_PROJECTS_DIR)}
    try:
        return _collect_stats()
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}


@router.get("/launch")
def launch_dashboard() -> dict:
    """Start nateherkai/token-dashboard on port 8080 (background process)."""
    global _DASHBOARD_PROC

    if _DASHBOARD_PROC is not None and _DASHBOARD_PROC.poll() is None:
        return {"ok": True, "status": "already_running", "url": "http://127.0.0.1:8080"}

    if not _DASHBOARD_DIR.exists():
        return {"ok": False, "reason": "token-dashboard not found", "expected": str(_DASHBOARD_DIR)}

    cli = _DASHBOARD_DIR / "cli.py"
    if not cli.exists():
        return {"ok": False, "reason": "cli.py not found"}

    try:
        _DASHBOARD_PROC = subprocess.Popen(
            [sys.executable, str(cli), "dashboard", "--no-browser"],
            cwd=str(_DASHBOARD_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"ok": True, "status": "started", "pid": _DASHBOARD_PROC.pid, "url": "http://127.0.0.1:8080"}
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}


@router.get("/status")
def dashboard_status() -> dict:
    """Check if token-dashboard background process is running."""
    global _DASHBOARD_PROC
    if _DASHBOARD_PROC is None:
        return {"running": False}
    if _DASHBOARD_PROC.poll() is None:
        return {"running": True, "pid": _DASHBOARD_PROC.pid, "url": "http://127.0.0.1:8080"}
    return {"running": False, "exit_code": _DASHBOARD_PROC.returncode}
