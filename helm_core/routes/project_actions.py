"""Project-level actions: bootstrap, template sync, export, queue-backlog, start Claude."""
from __future__ import annotations

import asyncio
import io
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from helm_core.db import db
from helm_core.events import log_event
from helm_core.services.bootstrap import (
    bootstrap_project_folder,
    launch_claude_win,
)

router = APIRouter(tags=["projects"])


@router.get("/projects/{pid}/export")
async def export_project(pid: int):
    """Download project as a zip: .helm.json, VISION.md, CLAUDE.md + last 50 tasks as markdown."""
    with db() as conn:
        r = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "project not found")
    proj = dict(r)
    path = Path(proj["path"])

    with db() as conn:
        tasks = conn.execute(
            "SELECT * FROM tasks WHERE project_id=? ORDER BY id DESC LIMIT 50", (pid,)
        ).fetchall()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        rj = path / ".helm.json"
        if rj.exists():
            zf.write(rj, ".helm.json")
        for fname in ("VISION.md", "CLAUDE.md", "README.md"):
            fp = path / fname
            if fp.exists():
                zf.write(fp, fname)
        lines = [
            f"# Задачи проекта: {proj['name']}\n\n"
            f"Экспорт последних {len(tasks)} задач\n"
        ]
        for t in tasks:
            t = dict(t)
            lines.append(f"## [{t['status']}] #{t['id']} {t['title']}")
            if t.get("description"):
                lines.append(f"\n{t['description']}\n")
            if t.get("error"):
                lines.append(f"\n> ❌ {t['error']}\n")
        zf.writestr("tasks.md", "\n".join(lines))

    buf.seek(0)
    safe_name = re.sub(r"[^\w\-]", "_", proj["name"])[:40]
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="helm-{safe_name}.zip"'
        },
    )


@router.post("/projects/{pid}/bootstrap")
async def bootstrap_project(pid: int) -> dict:
    path = bootstrap_project_folder(pid)
    await log_event(pid, None, "project.bootstrapped", {"path": str(path)})
    return {"ok": True, "path": str(path)}


@router.post("/projects/{pid}/sync-template")
async def sync_template(pid: int) -> dict:
    """Refresh scripts/ and .claude/ from template, preserve CLAUDE.md / VISION.md."""
    path = await asyncio.to_thread(bootstrap_project_folder, pid)
    await log_event(pid, None, "project.template_synced", {"path": str(path)})
    return {"ok": True, "path": str(path)}


@router.post("/projects/{pid}/queue-backlog")
async def queue_backlog(pid: int) -> dict:
    """Move all backlog tasks into the queue."""
    with db() as conn:
        r = conn.execute(
            "SELECT id FROM projects WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
        if not r:
            raise HTTPException(404, "project not found")
        cur = conn.execute(
            "UPDATE tasks SET status='queued' "
            "WHERE project_id=? AND status='backlog'",
            (pid,),
        )
        count = cur.rowcount
    await log_event(pid, None, "project.queue_backlog", {"queued": count})
    return {"ok": True, "queued": count}


@router.post("/projects/sync-all-templates")
async def sync_all_templates() -> dict:
    """Refresh templates across every project."""
    with db() as conn:
        pids = [r["id"] for r in conn.execute("SELECT id FROM projects").fetchall()]
    results = []
    for pid in pids:
        try:
            path = await asyncio.to_thread(bootstrap_project_folder, pid)
            results.append({"id": pid, "ok": True, "path": str(path)})
            await log_event(
                pid, None, "project.template_synced", {"path": str(path)}
            )
        except Exception as e:  # noqa: BLE001
            results.append({"id": pid, "ok": False, "error": str(e)})
    return {"results": results}


@router.post("/projects/{pid}/start")
async def start_claude(pid: int) -> dict:
    """Launch helm-work.bat in a fresh cmd window. Re-bootstrap only if the .bat is missing."""
    # pre-flight: Claude CLI must be in PATH
    if not shutil.which("claude"):
        raise HTTPException(
            400,
            "Claude Code CLI не найден в PATH. "
            "Установи с https://docs.anthropic.com/en/docs/claude-code "
            "и выполни: claude login",
        )

    with db() as conn:
        r = conn.execute(
            "SELECT path, name FROM projects WHERE id=?", (pid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "project not found")
    path = Path(r["path"])

    if sys.platform.startswith("win"):
        work_bat = path / "scripts" / "helm-work.bat"
        if not work_bat.exists():
            try:
                path = await asyncio.to_thread(bootstrap_project_folder, pid)
                work_bat = path / "scripts" / "helm-work.bat"
            except Exception as e:  # noqa: BLE001
                await log_event(
                    pid,
                    None,
                    "claude.launch_failed",
                    {"stage": "bootstrap", "error": str(e)},
                )
                raise HTTPException(500, f"bootstrap failed: {e}")
        if not work_bat.exists():
            await log_event(
                pid,
                None,
                "claude.launch_failed",
                {"error": f"not found after bootstrap: {work_bat}"},
            )
            raise HTTPException(500, f"helm-work.bat не найден: {work_bat}")
        try:
            method = await asyncio.to_thread(launch_claude_win, work_bat, path)
        except Exception as e:  # noqa: BLE001
            await log_event(pid, None, "claude.launch_failed", {"error": str(e)})
            raise HTTPException(500, f"launch failed: {e}")
        command_str = str(work_bat)
        await log_event(
            pid, None, "claude.launched", {"path": str(path), "method": method}
        )
    else:
        work_sh = path / "scripts" / "helm-work.sh"
        if not work_sh.exists():
            try:
                path = await asyncio.to_thread(bootstrap_project_folder, pid)
                work_sh = path / "scripts" / "helm-work.sh"
            except Exception as e:  # noqa: BLE001
                await log_event(
                    pid,
                    None,
                    "claude.launch_failed",
                    {"stage": "bootstrap", "error": str(e)},
                )
                raise HTTPException(500, f"bootstrap failed: {e}")
        if not work_sh.exists():
            raise HTTPException(500, f"helm-work.sh не найден: {work_sh}")
        try:
            subprocess.Popen(["bash", str(work_sh)], cwd=str(path))
        except Exception as e:  # noqa: BLE001
            await log_event(pid, None, "claude.launch_failed", {"error": str(e)})
            raise HTTPException(500, f"launch failed: {e}")
        command_str = str(work_sh)
        await log_event(pid, None, "claude.launched", {"path": str(path)})

    return {"ok": True, "path": str(path), "command": command_str}
