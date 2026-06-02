"""Project recap + smart launch endpoints."""
from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from helm_core.db import db, row

router = APIRouter(tags=["projects"])


def _git_log(path: str, n: int = 5) -> str:
    try:
        r = subprocess.run(
            ["git", "log", f"--max-count={n}", "--oneline", "--no-decorate"],
            cwd=path, capture_output=True, text=True, timeout=5,
        )
        return r.stdout.strip() or "- нет коммитов -"
    except Exception:
        return "- git недоступен -"


@router.get("/projects/{project_id}/recap")
async def get_project_recap(project_id: int):
    with db() as conn:
        proj = row(conn.execute(
            "SELECT * FROM projects WHERE id=? AND deleted_at IS NULL", (project_id,)
        ).fetchone())
        if not proj:
            raise HTTPException(404, "Проект не найден")
        tasks = conn.execute(
            """SELECT title, status, priority FROM tasks
               WHERE project_id=? ORDER BY status, priority, queue_order LIMIT 20""",
            (project_id,)
        ).fetchall()
        activity = conn.execute(
            """SELECT kind, summary FROM activity
               WHERE project_id=? ORDER BY timestamp DESC LIMIT 5""",
            (project_id,)
        ).fetchall()

    git_log = _git_log(proj["path"])
    todo    = [t for t in tasks if t["status"] in ("backlog", "queued")]
    in_prog = [t for t in tasks if t["status"] == "in_progress"]
    done    = [t for t in tasks if t["status"] == "done"]

    lines = [
        f"# {proj['name']}",
        f"Путь: {proj['path']}",
        "",
        "## Последние коммиты",
        git_log,
        "",
        f"## Задачи: {len(done)} готово · {len(in_prog)} в работе · {len(todo)} в очереди",
    ]
    if in_prog:
        lines += ["В работе:"] + [f"  • {t['title']}" for t in in_prog]
    if todo[:5]:
        lines += ["Следующие:"] + [f"  • {t['title']}" for t in todo[:5]]
    if activity:
        lines += ["", "## Последняя активность"] + [f"  {a['kind']}: {a['summary']}" for a in activity]

    return {"recap": "\n".join(lines), "project": dict(proj)}


class SmartLaunchIn(BaseModel):
    extra_prompt: str = ""


LAUNCH_TEMPLATE = """\
Ты открыт в проекте: {name}
Путь: {path}

{recap}

ИНСТРУКЦИИ:
1. Прочитай CLAUDE.md если есть
2. Используй superpowers:subagent-driven-development для параллельного выполнения
3. Используй superpowers:dispatching-parallel-agents для независимых задач
4. Начни с /gsd-resume-work или прочитай состояние проекта
{extra}
"""


@router.post("/projects/{project_id}/smart-launch")
async def smart_launch(project_id: int, body: SmartLaunchIn):
    with db() as conn:
        proj = row(conn.execute(
            "SELECT * FROM projects WHERE id=? AND deleted_at IS NULL", (project_id,)
        ).fetchone())
    if not proj:
        raise HTTPException(404, "Проект не найден")

    path = proj["path"]
    if not Path(path).exists():
        raise HTTPException(400, f"Папка не найдена: {path}")

    git_log = _git_log(path)
    with db() as conn:
        tasks = conn.execute(
            "SELECT title, status FROM tasks WHERE project_id=? AND status != 'done' LIMIT 10",
            (project_id,)
        ).fetchall()
    task_lines = "\n".join(f"  • [{t['status']}] {t['title']}" for t in tasks) or "  нет активных задач"
    recap = f"Последние коммиты:\n{git_log}\n\nАктивные задачи:\n{task_lines}"
    prompt = LAUNCH_TEMPLATE.format(name=proj["name"], path=path, recap=recap, extra=body.extra_prompt)

    try:
        # terminal_launcher экспортирует launch_terminal(), а не open_terminal().
        # Передаём промпт как claude --dangerously-skip-permissions -p "<prompt>"
        # но промпт многострочный - записываем во временный файл и передаём через stdin.
        # Проще: запускаем claude без -p, окно открывается в папке проекта с контекстом в title.
        from helm_core.services.terminal_launcher import launch_terminal

        # Экранируем промпт для bat-файла: используем временный файл prompt.txt
        import tempfile, os
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        )
        prompt_file = tmp.name
        try:
            tmp.write(prompt)
            tmp.close()
            # Запускаем claude --dangerously-skip-permissions; пользователь видит контекст сразу.
            # Бинарь конфигурируем через HELM_CLAUDE: native install лежит вне PATH uvicorn.
            claude_bin = os.environ.get("HELM_CLAUDE", "claude")
            command_line = f'"{claude_bin}" --dangerously-skip-permissions < "{prompt_file}"'
            launch_terminal(
                project_path=path,
                command_line=command_line,
                title=f"Claude :: {proj['name']}",
            )
        finally:
            try:
                os.unlink(prompt_file)
            except OSError:
                pass  # файл уже удалён или недоступен - не критично
    except Exception as e:
        raise HTTPException(500, f"Не удалось открыть терминал: {e}")

    return {"ok": True, "project_path": path}
