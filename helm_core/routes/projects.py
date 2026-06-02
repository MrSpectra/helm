"""/projects CRUD."""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException

import asyncio

from helm_core.db import db, get_setting, row
from helm_core.events import log_event
from helm_core.models import ProjectIn, ProjectUpdate
from helm_core.services import github_integration as gh

router = APIRouter(tags=["projects"])


# ── settings helpers ──────────────────────────────────────────────────────

def _setting_bool(key: str, default: bool) -> bool:
    """Прочитать bool из settings. Любые значения кроме '0','false','no','off' → True."""
    raw = (get_setting(key) or "").strip().lower()
    if not raw:
        return default
    return raw not in ("0", "false", "no", "off", "")


def _setting_str(key: str, default: str) -> str:
    raw = (get_setting(key) or "").strip()
    return raw if raw else default


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def _slugify(name: str) -> str:
    """ASCII-safe slug: транслитерирует кириллицу, дропает не-ASCII, схлопывает дефисы.

    Для имени GitHub-репо важно иметь только [a-z0-9-_], без пробелов и unicode.
    """
    s = (name or "").lower().strip()
    out: list[str] = []
    for ch in s:
        # кириллица → транслит
        if ch in _TRANSLIT:
            out.append(_TRANSLIT[ch])
        # ASCII-буквы/цифры/разрешённые символы
        elif ch.isascii() and (ch.isalnum() or ch in "-_"):
            out.append(ch)
        # разделители → дефис
        elif ch in " /\\.":
            out.append("-")
        # всё остальное - выкидываем
    cleaned = "".join(out)
    # схлопываем повторные дефисы
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    cleaned = cleaned.strip("-_")
    return cleaned or "project"


def projects_base_dir() -> Path:
    """Единая точка истины: куда идут новые проекты.

    Порядок: настройка ``projects_base_dir`` → ``~/HelmProjects``.
    Папка создаётся при первом обращении.
    """
    raw = (get_setting("projects_base_dir") or "").strip()
    p = Path(raw) if raw else (Path.home() / "HelmProjects")
    try:
        p.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return p


def _open_in_explorer(path: Path) -> bool:
    """Открыть папку в системном файл-менеджере (non-blocking)."""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception:
        return False


def _safe_git(args: list[str], cwd: Path, timeout: int = 5) -> str:
    """git wrapper без исключений. Пустая строка если нет git/нет репо."""
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        if out.returncode != 0:
            return ""
        return out.stdout
    except Exception:
        return ""


def _collect_project_stats(pid: int) -> dict:
    """Collect task stats and commits for a project to include in TG report."""
    import json as _json

    with db() as conn:
        stats = conn.execute(
            """SELECT
                COALESCE(SUM(status='done'), 0) AS done,
                COALESCE(SUM(status='failed'), 0) AS failed,
                COUNT(*) AS total
            FROM tasks WHERE project_id=?""",
            (pid,),
        ).fetchone()
        commit_rows = conn.execute(
            "SELECT sha, message FROM commits "
            "WHERE project_id=? ORDER BY timestamp DESC LIMIT 10",
            (pid,),
        ).fetchall()
        changed_files_rows = conn.execute(
            "SELECT changed_files FROM tasks "
            "WHERE project_id=? AND status='done' AND changed_files IS NOT NULL",
            (pid,),
        ).fetchall()

    commits = [{"sha": r["sha"], "msg": r["message"]} for r in commit_rows]

    all_files: set[str] = set()
    for row_item in changed_files_rows:
        try:
            files = _json.loads(row_item["changed_files"])
            all_files.update(files)
        except Exception:
            pass

    return {
        "tasks_done": int(stats["done"] or 0),
        "tasks_failed": int(stats["failed"] or 0),
        "tasks_total": int(stats["total"] or 0),
        "commits": commits,
        "changed_files_count": len(all_files),
    }


async def _send_project_review(pid: int, project_name: str, status: str) -> None:
    """Best-effort: build and send a project report to the review chat."""
    try:
        from helm_core.services.tg_review import build_project_report, send_review_report
        stats = _collect_project_stats(pid)
        msg = build_project_report(
            project_id=pid,
            project_name=project_name,
            tasks_done=stats["tasks_done"],
            tasks_failed=stats["tasks_failed"],
            tasks_total=stats["tasks_total"],
            commits=stats["commits"],
            changed_files_count=stats["changed_files_count"],
            status=status,
        )
        await asyncio.to_thread(send_review_report, msg, pid)
    except Exception as exc:  # noqa: BLE001
        await log_event(pid, None, "project.tg_report_failed", {"error": str(exc)[:200]})


@router.get("/projects")
def list_projects(include_deleted: bool = False) -> list[dict]:
    with db() as conn:
        if include_deleted:
            rows = conn.execute(
                "SELECT * FROM projects ORDER BY created_at DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM projects WHERE deleted_at IS NULL "
                "ORDER BY created_at DESC"
            ).fetchall()

        # Batch query: task stats per project (replaces N individual queries)
        stats_rows = conn.execute(
            """SELECT
                project_id,
                SUM(status='backlog')     AS backlog,
                SUM(status='queued')      AS queued,
                SUM(status='in_progress') AS in_progress,
                SUM(status='done')        AS done,
                SUM(status='failed')      AS failed
            FROM tasks
            GROUP BY project_id"""
        ).fetchall()
        stats_by_pid: dict[int, dict] = {
            r["project_id"]: dict(r) for r in stats_rows
        }

        # Batch query: latest commit per project
        commit_rows = conn.execute(
            """SELECT project_id, sha, message, MAX(timestamp) AS timestamp
            FROM commits
            GROUP BY project_id"""
        ).fetchall()
        commits_by_pid: dict[int, dict] = {
            r["project_id"]: dict(r) for r in commit_rows
        }

        # Batch query: one active (in_progress) task per project using MIN(id)
        active_rows = conn.execute(
            """SELECT id, project_id, title, started_at
            FROM tasks
            WHERE status='in_progress'
              AND id IN (
                  SELECT MIN(id) FROM tasks
                  WHERE status='in_progress'
                  GROUP BY project_id
              )"""
        ).fetchall()
        active_by_pid: dict[int, dict] = {
            r["project_id"]: dict(r) for r in active_rows
        }

        _empty_stats = {
            "backlog": 0, "queued": 0, "in_progress": 0, "done": 0, "failed": 0,
        }
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            pid = d["id"]
            st = stats_by_pid.get(pid, _empty_stats)
            d["stats"] = {k: st.get(k) or 0 for k in _empty_stats}
            # Flat fields expected by ProjectsList progress-bar in the frontend
            d["tasks_done"] = int(st.get("done") or 0)
            d["tasks_total"] = int(
                (st.get("backlog") or 0)
                + (st.get("queued") or 0)
                + (st.get("in_progress") or 0)
                + (st.get("done") or 0)
                + (st.get("failed") or 0)
            )
            d["last_commit"] = commits_by_pid.get(pid)
            d["active_task"] = active_by_pid.get(pid)
            out.append(d)
        return out


@router.post("/projects")
async def create_project(p: ProjectIn) -> dict:
    path = p.path
    if not path:
        base = projects_base_dir()
        slug = _slugify(p.name)
        path = str(base / slug)
        try:
            Path(path).mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    with db() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO projects(name, path, repo_url, vision, created_at) "
                "VALUES (?,?,?,?,?)",
                (p.name, path, p.repo_url, p.vision or "", time.time()),
            )
            pid = cur.lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(400, f"project '{p.name}' already exists")
    await log_event(pid, None, "project.created", {"name": p.name, "path": path})

    # ── Авто-создание GitHub-репо ─────────────────────────────────────────
    # По умолчанию включено (settings.gh_autocreate_on_new_project), можно
    # выключить per-call через body.auto_github=False. Если репо уже указан
    # в body.repo_url - не создаём, уважаем ручную привязку.
    auto_gh = p.auto_github
    if auto_gh is None:
        auto_gh = _setting_bool("gh_autocreate_on_new_project", True)

    gh_info: dict = {"attempted": bool(auto_gh), "created": False, "warnings": []}
    if auto_gh and not p.repo_url:
        priv = p.github_private if p.github_private is not None else \
            _setting_bool("gh_default_private", True)
        prefix = p.github_prefix if p.github_prefix is not None else \
            _setting_str("gh_repo_prefix", "helm-")
        repo_name = f"{prefix}{_slugify(p.name)}"
        project_path = Path(path)

        env_check = gh.ensure_gh_ready()
        if not env_check["ok"]:
            gh_info["warnings"].append(f"gh: {env_check['detail']}")
            await log_event(pid, None, "github.autocreate_skipped",
                            {"reason": env_check["detail"]})
        else:
            try:
                project_path.mkdir(parents=True, exist_ok=True)
                # 1. git init + .gitignore
                ginit = gh.git_init(project_path)
                if not ginit["ok"]:
                    gh_info["warnings"].append(f"git init: {ginit['detail']}")
                else:
                    gh.ensure_gitignore(project_path)
                    # 2. create repo
                    desc = (p.vision or "")[:150]
                    cr = gh.create_repo(
                        path=project_path, name=repo_name,
                        private=priv, description=desc,
                    )
                    if not cr["ok"]:
                        gh_info["warnings"].append(f"gh repo create: {cr['detail']}")
                    else:
                        repo_url = gh.repo_web_url(project_path) or cr.get("repo_url", "")
                        with db() as conn:
                            conn.execute(
                                "UPDATE projects SET repo_url=? WHERE id=?",
                                (repo_url, pid),
                            )
                        gh_info["created"] = True
                        gh_info["repo_url"] = repo_url
                        gh_info["private"] = priv
                        # 3. initial commit + push
                        cm = gh.commit_all(project_path, "chore: initial commit from helm")
                        if cm["ok"]:
                            gh_info["commit_sha"] = cm.get("sha", "")
                        else:
                            gh_info["warnings"].append(f"initial commit: {cm['detail']}")
                        pr = gh.push(project_path, set_upstream=True)
                        if not pr["ok"]:
                            gh_info["warnings"].append(f"initial push: {pr['detail']}")
                        await log_event(pid, None, "github.linked", {
                            "repo_url": repo_url, "created_new": True, "private": priv,
                        })
            except Exception as e:  # noqa: BLE001
                gh_info["warnings"].append(f"autocreate exception: {e}")
                await log_event(pid, None, "github.autocreate_failed", {"error": str(e)[:300]})

    return {"id": pid, "path": path, "github": gh_info}


@router.get("/projects/{pid}")
def get_project(pid: int) -> dict:
    with db() as conn:
        r = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            raise HTTPException(404, "not found")
        return dict(r)


@router.patch("/projects/{pid}")
async def update_project(pid: int, u: ProjectUpdate) -> dict:
    fields = {k: v for k, v in u.model_dump().items() if v is not None}
    if not fields:
        return {"ok": True}
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(
            f"UPDATE projects SET {sets} WHERE id=?", (*fields.values(), pid)
        )
    await log_event(pid, None, "project.updated", fields)
    # Sync: если проект перевели в финальный статус (ready/archived) - закрыть
    # связанные баги в БД телеграм-бота (best-effort).
    new_status = fields.get("project_status")
    if new_status in ("ready", "archived"):
        try:
            from helm_core.services.bot_sync import close_bugs_for_project
            res = close_bugs_for_project(pid)
            if res.get("ok") and res.get("closed", 0) > 0:
                await log_event(pid, None, "bot_sync.bugs_closed",
                                {"count": res["closed"], "ids": res.get("ids", [])})
        except Exception as e:  # noqa: BLE001
            await log_event(pid, None, "bot_sync.failed", {"error": str(e)[:200]})
        # Send project completion report to review chat (best-effort).
        with db() as conn:
            proj_row = conn.execute(
                "SELECT name FROM projects WHERE id=?", (pid,)
            ).fetchone()
        proj_name = proj_row["name"] if proj_row else f"project #{pid}"
        await _send_project_review(pid, proj_name, new_status)
    return {"ok": True}


@router.delete("/projects/{pid}")
async def delete_project(pid: int, delete_folder: bool = False) -> dict:
    """Soft delete: moves project to trash. Если ``delete_folder=true`` -
    дополнительно удаляет физическую папку проекта на диске (если она
    существует). Запись в БД помечается deleted_at вне зависимости от
    результата удаления папки."""
    with db() as conn:
        r = conn.execute(
            "SELECT name, path FROM projects WHERE id=?", (pid,)
        ).fetchone()
        if not r:
            raise HTTPException(404, "not found")
        conn.execute(
            "UPDATE projects SET deleted_at=? WHERE id=?", (time.time(), pid)
        )

    folder_deleted = False
    folder_error: str | None = None

    if delete_folder:
        path = (r["path"] or "").strip()
        if path:
            try:
                p = Path(path)
                if p.exists() and p.is_dir():
                    shutil.rmtree(p)
                    folder_deleted = True
            except Exception as e:
                folder_error = str(e)[:300]

    await log_event(
        pid, None, "project.deleted",
        {
            "id": pid, "name": r["name"],
            "delete_folder_requested": bool(delete_folder),
            "folder_deleted": folder_deleted,
            "folder_error": folder_error,
        },
    )
    out: dict = {"ok": True, "folder_deleted": folder_deleted}
    if folder_error:
        out["folder_error"] = folder_error
    return out


@router.post("/projects/{pid}/restore")
async def restore_project(pid: int) -> dict:
    """Restore a project from trash."""
    with db() as conn:
        r = conn.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            raise HTTPException(404, "not found")
        conn.execute("UPDATE projects SET deleted_at=NULL WHERE id=?", (pid,))
    await log_event(pid, None, "project.restored", {"id": pid})
    return {"ok": True}


@router.post("/projects/{pid}/archive")
async def archive_project(pid: int) -> dict:
    """Move project to archive (project_status='archived'). Project stays accessible."""
    with db() as conn:
        r = conn.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            raise HTTPException(404, "not found")
        conn.execute(
            "UPDATE projects SET project_status='archived' WHERE id=?", (pid,)
        )
    await log_event(pid, None, "project.archived", {"id": pid})
    # Sync: закрыть связанные баги в БД телеграм-бота
    try:
        from helm_core.services.bot_sync import close_bugs_for_project
        res = close_bugs_for_project(pid)
        if res.get("ok") and res.get("closed", 0) > 0:
            await log_event(pid, None, "bot_sync.bugs_closed",
                            {"count": res["closed"], "ids": res.get("ids", [])})
    except Exception as e:  # noqa: BLE001
        await log_event(pid, None, "bot_sync.failed", {"error": str(e)[:200]})
    # Send project completion report to review chat (best-effort).
    await _send_project_review(pid, r["name"], "archived")
    return {"ok": True}


@router.post("/projects/{pid}/unarchive")
async def unarchive_project(pid: int) -> dict:
    """Restore project from archive back to planned status."""
    with db() as conn:
        r = conn.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            raise HTTPException(404, "not found")
        conn.execute(
            "UPDATE projects SET project_status='planned' WHERE id=?", (pid,)
        )
    await log_event(pid, None, "project.unarchived", {"id": pid})
    return {"ok": True}


@router.get("/projects/{pid}/session-report")
def session_report(pid: int) -> dict:
    """Return a summary of the latest batch: done/failed tasks, changed files,
    commits, and aggregated token cost since the last review checkpoint."""
    with db() as conn:
        # Find the timestamp of the last review_requested event
        last_review = conn.execute(
            "SELECT COALESCE(MAX(timestamp), 0) AS ts FROM events "
            "WHERE project_id=? AND type='project.review_requested'",
            (pid,),
        ).fetchone()
        since_ts = float(last_review["ts"] or 0.0)

        # Tasks completed since last review
        task_rows = conn.execute(
            "SELECT id, title, status, summary, changed_files, commit_sha, commit_msg, "
            "started_at, completed_at, error "
            "FROM tasks WHERE project_id=? AND status IN ('done','failed') "
            "AND COALESCE(completed_at, 0) > ? ORDER BY completed_at ASC",
            (pid, since_ts),
        ).fetchall()

        # Token cost since last review
        cost_row = conn.execute(
            "SELECT COALESCE(SUM(cost_usd),0) AS total_cost, "
            "COALESCE(SUM(input_tokens),0) AS total_in, "
            "COALESCE(SUM(output_tokens),0) AS total_out "
            "FROM token_usage WHERE project_id=? AND ts > ?",
            (pid, since_ts),
        ).fetchone()

    tasks = [dict(r) for r in task_rows]
    done_tasks = [t for t in tasks if t["status"] == "done"]
    failed_tasks = [t for t in tasks if t["status"] == "failed"]

    # Aggregate changed files
    all_files: list[str] = []
    for t in done_tasks:
        if t.get("changed_files"):
            try:
                import json
                files = json.loads(t["changed_files"])
                all_files.extend(files)
            except Exception:
                pass

    # Deduplicate files
    seen: set[str] = set()
    unique_files = [f for f in all_files if f not in seen and not seen.add(f)]

    # Commits
    commits = [
        {"sha": t["commit_sha"], "msg": t["commit_msg"], "task_id": t["id"]}
        for t in done_tasks
        if t.get("commit_sha")
    ]

    return {
        "since_ts": since_ts,
        "done_count": len(done_tasks),
        "failed_count": len(failed_tasks),
        "tasks": tasks,
        "changed_files": unique_files[:50],
        "commits": commits,
        "cost_usd": round(float(cost_row["total_cost"] or 0.0), 4),
        "input_tokens": int(cost_row["total_in"] or 0),
        "output_tokens": int(cost_row["total_out"] or 0),
    }


@router.delete("/projects/{pid}/purge")
async def purge_project(pid: int) -> dict:
    """Permanent delete (including all tasks)."""
    with db() as conn:
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    await log_event(None, None, "project.purged", {"id": pid})
    return {"ok": True}


# ─────────────────────────────────────────────────────────────
#  Папка проектов (единое место для всех версий)
# ─────────────────────────────────────────────────────────────
@router.get("/projects/root")
def projects_root() -> dict:
    """Где по умолчанию живут все проекты + что в этой папке сейчас.

    Возвращает путь, существует ли он, и список подпапок первого уровня
    с короткой git-инфой (ветка, кол-во коммитов, размер).
    """
    base = projects_base_dir()
    entries: list[dict] = []
    if base.exists():
        try:
            for child in sorted(base.iterdir(), key=lambda x: x.name.lower()):
                if not child.is_dir() or child.name.startswith("."):
                    continue
                is_repo = (child / ".git").exists()
                branch = ""
                commits_count = 0
                last_commit = ""
                if is_repo:
                    branch = _safe_git(
                        ["rev-parse", "--abbrev-ref", "HEAD"], child
                    ).strip()
                    cnt = _safe_git(["rev-list", "--count", "HEAD"], child).strip()
                    try:
                        commits_count = int(cnt) if cnt else 0
                    except ValueError:
                        commits_count = 0
                    last_commit = _safe_git(
                        ["log", "-1", "--pretty=format:%h %s"], child
                    ).strip()
                try:
                    mtime = child.stat().st_mtime
                except Exception:
                    mtime = 0.0
                entries.append(
                    {
                        "name": child.name,
                        "path": str(child),
                        "is_repo": is_repo,
                        "branch": branch,
                        "commits": commits_count,
                        "last_commit": last_commit,
                        "mtime": mtime,
                    }
                )
        except Exception:
            pass

    # Пробросим также флаг: настройка задана вручную или дефолт
    raw_setting = (get_setting("projects_base_dir") or "").strip()
    return {
        "path": str(base),
        "exists": base.exists(),
        "is_default": not raw_setting,
        "entries": entries,
        "count": len(entries),
    }


@router.post("/projects/root/open")
async def projects_root_open() -> dict:
    """Открыть корневую папку проектов в системном проводнике."""
    base = projects_base_dir()
    ok = _open_in_explorer(base)
    return {"ok": ok, "path": str(base)}


@router.post("/projects/{pid}/open-folder")
async def open_project_folder(pid: int) -> dict:
    """Открыть папку конкретного проекта в проводнике."""
    with db() as conn:
        r = conn.execute("SELECT path, name FROM projects WHERE id=?", (pid,)).fetchone()
        if not r:
            raise HTTPException(404, "not found")
    path = Path(r["path"] or "")
    if not path.exists():
        raise HTTPException(404, f"папка не существует: {path}")
    ok = _open_in_explorer(path)
    return {"ok": ok, "path": str(path)}


@router.get("/projects/{pid}/git-log")
def project_git_log(pid: int, limit: int = 20) -> dict:
    """Последние N коммитов из реальной git-папки проекта.

    Отличается от /commits тем, что читает прямо из репозитория - видно
    даже коммиты, которые Helm не записал (ручные правки, внешние rebase).
    """
    with db() as conn:
        r = conn.execute(
            "SELECT path, name FROM projects WHERE id=?", (pid,)
        ).fetchone()
        if not r:
            raise HTTPException(404, "not found")
    path = Path(r["path"] or "")
    if not path.exists():
        return {"ok": False, "error": "папка не существует", "commits": []}
    if not (path / ".git").exists():
        return {"ok": False, "error": "не git-репозиторий", "commits": []}

    # Формат: hash|short|author|timestamp|subject
    fmt = "%H|%h|%an|%at|%s"
    raw = _safe_git(["log", f"-{int(limit)}", f"--pretty=format:{fmt}"], path)
    commits: list[dict] = []
    for line in raw.splitlines():
        parts = line.split("|", 4)
        if len(parts) != 5:
            continue
        try:
            ts = int(parts[3])
        except ValueError:
            ts = 0
        commits.append(
            {
                "sha": parts[0],
                "short": parts[1],
                "author": parts[2],
                "ts": ts,
                "message": parts[4],
            }
        )

    branch = _safe_git(["rev-parse", "--abbrev-ref", "HEAD"], path).strip()
    return {
        "ok": True,
        "path": str(path),
        "branch": branch,
        "count": len(commits),
        "commits": commits,
    }
