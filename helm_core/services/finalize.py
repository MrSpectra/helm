"""Финализация проекта — анализ + git push + Telegram-сводка.

Вызывается из route ``POST /projects/{pid}/finalize``.

Режимы (управляются параметром ``dry_run`` + ``projects.run_mode``):

* ``dry_run=True`` или ``run_mode='review'`` →
   * собирается отчёт FINAL_REPORT.md в папке проекта (но без коммита)
   * в Telegram уходит уведомление «проект готов к финализации, апрувни»
   * НЕТ коммита и push — ждём ``/approve-finalize`` или повторного вызова без dry_run

* ``dry_run=False`` (или run_mode='autopilot') →
   * пишется FINAL_REPORT.md
   * ``git add/commit/push``
   * в Telegram уходит полная сводка со ссылкой на коммит на GitHub
   * пишется event ``project.finalized``

Никогда не падаем наружу — любой git/tg сбой попадает в возвращаемый
словарь ``warnings``, чтобы UI/вызывающий мог показать что пошло не так.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from helm_core.db import db
from helm_core.events import log_event
from helm_core.services import github_integration as gh
from helm_core.services.tg_alert import send_tg_alert


_FINAL_REPORT_FILENAME = "FINAL_REPORT.md"
_DRAFT_REPORT_FILENAME = "FINAL_REPORT.draft.md"


# ── сбор данных ──────────────────────────────────────────────────────────


def _gather_project_stats(pid: int) -> dict[str, Any]:
    """Собрать агрегированную статистику по проекту.

    Возвращает dict с полями: project (row), done_tasks, failed_tasks,
    all_tasks_count, commits, first_commit_ts, last_commit_ts.
    """
    with db() as conn:
        proj_row = conn.execute(
            "SELECT * FROM projects WHERE id=?", (pid,)
        ).fetchone()
        if not proj_row:
            raise LookupError(f"project {pid} not found")

        tasks = conn.execute(
            "SELECT * FROM tasks WHERE project_id=? ORDER BY id ASC", (pid,)
        ).fetchall()

        commits = conn.execute(
            "SELECT * FROM commits WHERE project_id=? ORDER BY timestamp ASC",
            (pid,),
        ).fetchall()

    project = dict(proj_row)
    tasks = [dict(t) for t in tasks]
    commits = [dict(c) for c in commits]

    done = [t for t in tasks if t["status"] == "done"]
    failed = [t for t in tasks if t["status"] == "failed"]

    return {
        "project": project,
        "all_tasks": tasks,
        "done_tasks": done,
        "failed_tasks": failed,
        "commits": commits,
    }


# ── рендер markdown-отчёта ───────────────────────────────────────────────


def _fmt_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)}с"
    if seconds < 3600:
        return f"{int(seconds // 60)}м"
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    return f"{h}ч {m}м" if m else f"{h}ч"


def render_report(stats: dict[str, Any]) -> str:
    proj = stats["project"]
    all_tasks = stats["all_tasks"]
    done = stats["done_tasks"]
    failed = stats["failed_tasks"]
    commits = stats["commits"]

    ts = time.strftime("%Y-%m-%d %H:%M")
    lines: list[str] = [
        f"# Финальный отчёт — {proj['name']}",
        "",
        f"_Сгенерирован Helm: {ts}_",
        "",
        "## Итог",
        "",
        f"- Задач всего: **{len(all_tasks)}**",
        f"- Выполнено: **{len(done)}**",
        f"- Провалено: **{len(failed)}**",
        f"- Коммитов: **{len(commits)}**",
    ]

    if commits:
        duration = commits[-1]["timestamp"] - commits[0]["timestamp"]
        if duration > 0:
            lines.append(f"- Длительность работы: **{_fmt_duration(duration)}**")
    lines.append("")

    # Vision проекта — напоминание цели
    if proj.get("vision"):
        lines.append("## Цель проекта")
        lines.append("")
        lines.append(proj["vision"].strip())
        lines.append("")

    # Задачи с их summary
    lines.append("## Что сделано")
    lines.append("")
    if not done:
        lines.append("_нет завершённых задач_")
    else:
        for t in done:
            lines.append(f"### ✅ #{t['id']} — {t['title']}")
            if t.get("description"):
                lines.append("")
                lines.append(f"> {t['description'].strip()}")
            summ = (t.get("summary") or "").strip()
            if summ:
                lines.append("")
                lines.append(summ)
            lines.append("")

    if failed:
        lines.append("## Провалившиеся задачи")
        lines.append("")
        for t in failed:
            lines.append(f"- ❌ #{t['id']} {t['title']}" + (f" — `{t['error'][:120]}`" if t.get("error") else ""))
        lines.append("")

    # Коммиты (последние 20)
    lines.append("## Коммиты")
    lines.append("")
    if not commits:
        lines.append("_коммитов не было_")
    else:
        shown = commits[-20:]
        for c in shown:
            short_sha = (c.get("sha") or "")[:7]
            msg = (c.get("message") or "").splitlines()[0][:120]
            lines.append(f"- `{short_sha}` — {msg}")
    lines.append("")

    return "\n".join(lines)


# ── форматтер Telegram-сообщения ─────────────────────────────────────────


def _escape_html(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_telegram_message(
    stats: dict[str, Any],
    repo_url: str,
    commit_sha: str,
    dry_run: bool,
) -> str:
    proj = stats["project"]
    done_count = len(stats["done_tasks"])
    failed_count = len(stats["failed_tasks"])
    commits = stats["commits"]

    if dry_run:
        header = f"⏸️ <b>Проект готов к финализации</b>\n<b>{_escape_html(proj['name'])}</b>"
    else:
        header = f"🏁 <b>Проект завершён</b>\n<b>{_escape_html(proj['name'])}</b>"

    body_lines = [
        header,
        "",
        f"✅ Задач: <b>{done_count}</b>",
    ]
    if failed_count:
        body_lines.append(f"❌ Провалено: <b>{failed_count}</b>")
    body_lines.append(f"📦 Коммитов: <b>{len(commits)}</b>")

    # Первые несколько задач для контекста
    if stats["done_tasks"]:
        body_lines.append("")
        body_lines.append("<b>Что сделали:</b>")
        for t in stats["done_tasks"][:6]:
            body_lines.append(f"• {_escape_html(t['title'])[:80]}")
        if len(stats["done_tasks"]) > 6:
            body_lines.append(f"• …ещё {len(stats['done_tasks']) - 6}")

    if dry_run:
        body_lines.append("")
        body_lines.append("🔍 Открой дашборд и апрувни <b>Finalize</b> — тогда запушу и пришлю итог.")
    else:
        if commit_sha and repo_url:
            short = commit_sha[:7]
            body_lines.append("")
            body_lines.append(f'📎 <a href="{repo_url}/commit/{commit_sha}">коммит {short}</a>')
        elif repo_url:
            body_lines.append("")
            body_lines.append(f'📎 <a href="{repo_url}">репозиторий</a>')

    return "\n".join(body_lines)


# ── основная точка входа ────────────────────────────────────────────────


async def finalize_project(pid: int, dry_run: bool) -> dict[str, Any]:
    """Собрать отчёт, (опционально) закоммитить + запушить, отправить в TG.

    Возвращает dict с полями:
      ok (bool), dry_run (bool), report_path (str), commit_sha (str|None),
      repo_url (str), telegram_sent (bool), warnings (list[str]), stats (dict).
    """
    stats = _gather_project_stats(pid)
    proj = stats["project"]
    project_path = Path(proj["path"])
    warnings: list[str] = []

    # 1. Рендерим отчёт
    report_text = render_report(stats)
    filename = _DRAFT_REPORT_FILENAME if dry_run else _FINAL_REPORT_FILENAME
    report_path = project_path / filename
    try:
        project_path.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_text, encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        warnings.append(f"не смог записать {filename}: {e}")

    commit_sha = ""
    repo_url = gh.repo_web_url(project_path)

    # 2. В dry_run — пропускаем git, только уведомляем
    if not dry_run:
        # Если draft-отчёт остался от предыдущего прогона — чистим
        draft = project_path / _DRAFT_REPORT_FILENAME
        if draft.exists():
            try:
                draft.unlink()
            except Exception:
                pass

        commit_result = gh.commit_all(project_path, "helm: final report")
        if not commit_result["ok"]:
            warnings.append(f"commit: {commit_result['detail']}")
        else:
            commit_sha = commit_result.get("sha", "") or gh.head_sha(project_path)

        # push — только если есть origin
        if gh.get_remote_url(project_path):
            push_result = gh.push(project_path, set_upstream=False)
            if not push_result["ok"]:
                # Первый пуш может требовать -u
                push_result = gh.push(project_path, set_upstream=True)
            if not push_result["ok"]:
                warnings.append(f"push: {push_result['detail']}")
        else:
            warnings.append("origin не настроен — push пропущен")

    # 3. Telegram
    tg_msg = render_telegram_message(
        stats=stats,
        repo_url=repo_url,
        commit_sha=commit_sha,
        dry_run=dry_run,
    )
    tg_sent = False
    try:
        send_tg_alert(tg_msg)
        tg_sent = True
    except Exception as e:  # noqa: BLE001
        warnings.append(f"telegram: {e}")

    # 4. Событие
    try:
        await log_event(
            pid,
            None,
            "project.finalized" if not dry_run else "project.finalize_preview",
            {
                "dry_run": dry_run,
                "done": len(stats["done_tasks"]),
                "failed": len(stats["failed_tasks"]),
                "commit": commit_sha[:7] if commit_sha else "",
            },
        )
    except Exception as e:  # noqa: BLE001
        warnings.append(f"event: {e}")

    return {
        "ok": True,
        "dry_run": dry_run,
        "report_path": str(report_path),
        "commit_sha": commit_sha,
        "repo_url": repo_url,
        "telegram_sent": tg_sent,
        "warnings": warnings,
        "stats": {
            "done": len(stats["done_tasks"]),
            "failed": len(stats["failed_tasks"]),
            "commits": len(stats["commits"]),
        },
    }
