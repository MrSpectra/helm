"""GitHub + финализация — новые route'ы.

Endpoints:
  POST /projects/{pid}/github-init   — git init + create/link GitHub repo + initial push
  POST /projects/{pid}/finalize      — финализация (auto/dry_run зависит от run_mode)
  POST /projects/{pid}/approve-finalize — утвердить dry_run-отчёт и реально запушить

Все endpoints идемпотентны — безопасно вызывать несколько раз.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from helm_core.db import db
from helm_core.events import log_event
from helm_core.services import github_integration as gh
from helm_core.services.finalize import finalize_project

router = APIRouter(tags=["github+finalize"])


# ── helpers ──────────────────────────────────────────────────────────────


def _get_project(pid: int) -> dict:
    with db() as conn:
        r = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, f"project {pid} not found")
    return dict(r)


def _update_repo_url(pid: int, repo_url: str) -> None:
    with db() as conn:
        conn.execute("UPDATE projects SET repo_url=? WHERE id=?", (repo_url, pid))


# ── models ───────────────────────────────────────────────────────────────


class GithubInitBody(BaseModel):
    # Если передать — будет использован как имя нового репо (формат "owner/repo"
    # для создания через `gh repo create`, либо просто "repo" — тогда gh выберет
    # текущего залогиненного юзера).
    repo_name: Optional[str] = None
    # Если передать — НЕ создаём новый репо, а линкуем с уже существующим.
    # Формат: "owner/repo". Пример: "octocat/hello-world".
    link_existing: Optional[str] = None
    # Приватный ли репо (только для create). По умолчанию True.
    private: bool = True
    # Делать ли initial commit + push после инита. По умолчанию True.
    initial_push: bool = True


# ── endpoints ────────────────────────────────────────────────────────────


@router.post("/projects/{pid}/github-init")
async def github_init(pid: int, body: GithubInitBody) -> dict:
    """Подключить проект к GitHub. Две ветки:

    - ``link_existing="owner/repo"`` → просто привязать remote к существующему репо.
    - ``repo_name="repo"`` (или пусто → имя проекта) → создать НОВЫЙ репо через gh.

    В любом случае: git init (если не было), .gitignore, initial commit + push.
    """
    project = _get_project(pid)
    path = Path(project["path"])
    if not path.exists():
        raise HTTPException(400, f"папка проекта не существует: {path}")

    warnings: list[str] = []

    # 1. git init + .gitignore
    r = gh.git_init(path)
    if not r["ok"]:
        raise HTTPException(500, f"git init: {r['detail']}")
    gh.ensure_gitignore(path)

    # 2. Линк или создание репо
    if body.link_existing:
        link = gh.link_existing_repo(path, body.link_existing)
        if not link["ok"]:
            raise HTTPException(400, f"link: {link['detail']}")
        repo_url = link.get("repo_url", "")
    else:
        name = body.repo_name or project["name"]
        desc = (project.get("vision") or "")[:150]
        create = gh.create_repo(
            path=path,
            name=name,
            private=body.private,
            description=desc,
        )
        if not create["ok"]:
            raise HTTPException(400, f"gh repo create: {create['detail']}")
        repo_url = create.get("repo_url", "")

    # 3. Сохранить repo_url в проекте
    web_url = gh.repo_web_url(path) or repo_url
    _update_repo_url(pid, web_url)

    # 4. Initial commit + push
    commit_sha = ""
    if body.initial_push:
        cm = gh.commit_all(path, "chore: initial commit from helm")
        if cm["ok"]:
            commit_sha = cm.get("sha", "") or gh.head_sha(path)
        else:
            warnings.append(f"initial commit: {cm['detail']}")

        pr = gh.push(path, set_upstream=True)
        if not pr["ok"]:
            warnings.append(f"initial push: {pr['detail']}")

    await log_event(
        pid, None, "github.linked",
        {"repo_url": web_url, "created_new": bool(not body.link_existing)},
    )

    return {
        "ok": True,
        "repo_url": web_url,
        "commit_sha": commit_sha,
        "warnings": warnings,
    }


@router.post("/projects/{pid}/finalize")
async def finalize(pid: int, dry_run: Optional[bool] = None) -> dict:
    """Финализация проекта.

    Параметр ``dry_run`` (query или body):
    - ``None`` (дефолт) → берём из ``project.run_mode``: ``review`` → dry_run=True,
      ``autopilot`` и ``full`` → dry_run=False.
    - ``True`` → форсируем dry-run (черновой отчёт + уведомление без push).
    - ``False`` → форсируем полный прогон (commit + push + TG).
    """
    project = _get_project(pid)

    if dry_run is None:
        run_mode = (project.get("run_mode") or "autopilot").lower()
        effective_dry_run = run_mode == "review"
    else:
        effective_dry_run = bool(dry_run)

    result = await finalize_project(pid, dry_run=effective_dry_run)
    return result


@router.post("/projects/{pid}/approve-finalize")
async def approve_finalize(pid: int) -> dict:
    """Утвердить черновой отчёт и выполнить реальный финализ (commit+push+TG).

    Используется после того как ``/finalize`` в режиме dry_run положил
    ``FINAL_REPORT.draft.md`` и пользователь всё просмотрел.
    """
    result = await finalize_project(pid, dry_run=False)
    return result
