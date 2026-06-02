"""Embedded parallel executor for Helm.

Runs inside the FastAPI process as a pool of asyncio workers. Each worker:
  1. Heartbeats into the ``workers`` table.
  2. Waits out any active Claude rate-limit.
  3. Picks a project that (a) isn't paused, (b) has queued/backlog tasks,
     (c) hasn't reached its ``parallel_limit`` of concurrent workers.
  4. Atomically claims the next task from that project's queue.
  5. Creates a git worktree (if the project is a git repo) or uses the
     project root directly (sequential projects only, ``parallel_limit=1``).
  6. Runs Claude CLI headless with a prompt built from the task.
  7. Commits + merges back, or records failure.
  8. Sleeps briefly and loops.

The pool is a singleton (``POOL``) started in the FastAPI ``lifespan``.
Users don't call "Start pool" - the pool just is. Whether a project actually
runs depends on its pause/resume state and the global ``parallel_enabled``
setting.
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from typing import Optional

from helm_core import control, settings_store
from helm_core.db import db
from helm_core.events import log_event
from helm_core.services import worktree

# Local Claude CLI runner - handles subprocess + rate-limit detection.
from helm_core.services import claude_runner as _claude_runner

_RUNNER_AVAILABLE = True


LOGS_DIR = Path.home() / ".helm" / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Fallback defaults if settings are missing - aligned with settings_store.
_DEFAULT_POLL = 3
_DEFAULT_GLOBAL_CAP = 3
_DEFAULT_TIMEOUT_MIN = 60


# ─────────────────────────────────────────────────────────────────────────
def _int_setting(key: str, default: int) -> int:
    try:
        v = settings_store.get(key)
        return int(v) if v is not None else default
    except Exception:
        return default


def _bool_setting(key: str, default: bool) -> bool:
    try:
        v = settings_store.get(key)
        return bool(v) if v is not None else default
    except Exception:
        return default


_EFFORT_HINTS = {
    "low": (
        "## Бюджет усилий: LOW\n"
        "Экономь токены. Минимум исследования, короткий план, одна попытка. "
        "Не перечитывай файлы без необходимости, не исследуй смежные куски кода - "
        "только то что требуется для задачи. Пиши лаконично."
    ),
    "medium": (
        "## Бюджет усилий: MEDIUM\n"
        "Разумный баланс исследования и действия. Прочитай то что нужно, "
        "сделай задачу, не увлекайся рефакторингом смежных файлов."
    ),
    "high": (
        "## Бюджет усилий: HIGH\n"
        "Разберись глубоко. Прочитай связанные файлы, учти edge-cases, "
        "проверь, что изменения не ломают соседнюю логику. Можно позволить "
        "себе дополнительное исследование."
    ),
}


def _build_prompt(task: dict, project: dict) -> str:
    """Compose the Claude prompt from task + project context + global instructions."""
    pieces: list[str] = []
    claude_instr = (settings_store.get("claude_instructions") or "").strip()
    if claude_instr:
        pieces.append(claude_instr)

    pieces.append(f"# Проект: {project.get('name','?')}")
    vision = (project.get("vision") or "").strip()
    if vision:
        pieces.append(f"## Видение проекта\n{vision}")

    pieces.append(f"## Задача (#{task['id']}): {task['title']}")
    desc = (task.get("description") or "").strip()
    if desc:
        pieces.append(f"### Описание\n{desc}")
    acc = (task.get("acceptance") or "").strip()
    if acc:
        pieces.append(f"### Критерии приёмки\n{acc}")

    mode = task.get("mode") or "hybrid"
    mode_hint = {
        "autopilot": "Режим: autopilot - действуй быстро и прагматично, без лишних вопросов.",
        "pr": "Режим: pr - готовь диф как для PR-ревью: аккуратно, с тестами и подробным commit-сообщением.",
        "hybrid": "Режим: hybrid - баланс между скоростью и качеством.",
    }.get(mode, "Режим: hybrid")
    pieces.append(mode_hint)

    # Effort hint - only when project has effort_mode='fixed'. In 'auto' mode
    # (default) we don't inject any hint and let Claude pick per-task.
    if (project.get("effort_mode") or "auto") == "fixed":
        level = (project.get("effort_fixed") or "medium").lower()
        hint = _EFFORT_HINTS.get(level)
        if hint:
            pieces.append(hint)

    pieces.append(
        "## Инструкция\n"
        "Выполни задачу. Редактируй файлы по необходимости. Когда закончишь - "
        "убедись что изменения на диске. Если работаешь в git-репо, изменения "
        "могут быть оставлены незакоммиченными - Helm сам закоммитит. "
        "Не задавай уточняющих вопросов - прими лучшее разумное решение и действуй."
    )
    return "\n\n".join(pieces)


# ─────────────────────────────────────────────────────────────────────────
class WorkerPool:
    def __init__(self) -> None:
        self._tasks: list[asyncio.Task] = []
        self._stop = asyncio.Event()
        self._n = _DEFAULT_GLOBAL_CAP

    # ---- lifecycle ----
    async def start(self, n: Optional[int] = None) -> None:
        if self._tasks:
            return
        if not _bool_setting("parallel_enabled", True):
            print("[pool] parallel_enabled=false - executor not started")
            return
        if not _RUNNER_AVAILABLE:
            print("[pool] claude_runner unavailable - executor not started")
            return
        self._n = n if n is not None else _int_setting(
            "max_parallel_tasks_global", _DEFAULT_GLOBAL_CAP
        )
        if self._n < 1:
            self._n = 1
        self._stop.clear()
        self._register_workers()
        for wid in range(1, self._n + 1):
            t = asyncio.create_task(self._loop(wid), name=f"helm-worker-{wid}")
            self._tasks.append(t)
        await log_event(None, None, "pool.started", {"n": self._n})

    async def stop(self) -> None:
        self._stop.set()
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks.clear()
        try:
            await log_event(None, None, "pool.stopped", {})
        except Exception:
            pass

    def is_running(self) -> bool:
        return bool(self._tasks) and not self._stop.is_set()

    def size(self) -> int:
        return self._n

    def status(self) -> dict:
        with db() as conn:
            rows = conn.execute(
                "SELECT id, status, project_id, current_task_id, last_heartbeat "
                "FROM workers ORDER BY id"
            ).fetchall()
        return {
            "running": self.is_running(),
            "size": self._n,
            "workers": [dict(r) for r in rows],
        }

    # ---- internals ----
    def _register_workers(self) -> None:
        now = time.time()
        with db() as conn:
            # Clear stale workers from previous run; reset slots 1..N.
            conn.execute(
                "UPDATE workers SET status='stopped', current_task_id=NULL, project_id=NULL"
            )
            for wid in range(1, self._n + 1):
                conn.execute(
                    """INSERT INTO workers (id, status, started_at, last_heartbeat)
                       VALUES (?, 'idle', ?, ?)
                       ON CONFLICT(id) DO UPDATE SET
                           status='idle', last_heartbeat=excluded.last_heartbeat,
                           current_task_id=NULL, project_id=NULL,
                           started_at=excluded.started_at""",
                    (wid, now, now),
                )

    def _heartbeat(
        self,
        wid: int,
        status: str,
        project_id: Optional[int],
        task_id: Optional[int],
    ) -> None:
        with db() as conn:
            conn.execute(
                "UPDATE workers SET status=?, project_id=?, current_task_id=?, "
                "last_heartbeat=? WHERE id=?",
                (status, project_id, task_id, time.time(), wid),
            )

    # ---- main loop ----
    async def _loop(self, wid: int) -> None:
        await log_event(None, None, "worker.started", {"id": wid})
        poll = max(1, _int_setting("worker_poll_interval_sec", _DEFAULT_POLL))
        try:
            while not self._stop.is_set():
                self._heartbeat(wid, "idle", None, None)

                # Re-check config live.
                if not _bool_setting("parallel_enabled", True):
                    await self._sleep(poll)
                    continue

                # Respect rate-limit.
                if await self._wait_for_rate_limit(poll):
                    continue

                claim = self._claim_next_task(wid)
                if claim is None:
                    await self._sleep(poll)
                    continue
                project, task = claim
                try:
                    await self._run_task(wid, project, task)
                except Exception as e:  # noqa: BLE001
                    # Never let a worker die - log and mark failed.
                    await self._finish_task(
                        task["id"],
                        project["id"],
                        status="failed",
                        error=f"worker exception: {e}",
                    )
        except asyncio.CancelledError:
            pass
        finally:
            self._heartbeat(wid, "stopped", None, None)
            try:
                await log_event(None, None, "worker.stopped", {"id": wid})
            except Exception:
                pass

    async def _sleep(self, sec: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=sec)
        except asyncio.TimeoutError:
            pass

    # ---- rate-limit gate ----
    async def _wait_for_rate_limit(self, poll: int) -> bool:
        """If limited, sleep briefly and return True so the outer loop re-checks."""
        try:
            from helm_core import rate_limit as _rl
        except Exception:
            return False
        try:
            allowed, _reason = _rl.gate()
        except Exception:
            return False
        if allowed:
            return False
        active = _rl.current() or {}
        reset_at = active.get("reset_at")
        if reset_at:
            remaining = max(1.0, reset_at - time.time() + 1)
            wait = min(poll * 5, remaining)
        else:
            wait = poll * 5
        await self._sleep(wait)
        return True

    # ---- task claim ----
    def _claim_next_task(self, wid: int) -> Optional[tuple[dict, dict]]:
        """Atomically pick a task from a project that has capacity + isn't paused.

        Returns (project_dict, task_dict) or None.
        """
        with db() as conn:
            # Candidate projects: not deleted, with a pending task, sorted by
            # (least utilised first, then by id for stability).
            candidates = conn.execute(
                """
                SELECT p.id, p.name, p.path, p.vision, p.parallel_limit, p.main_branch,
                       p.run_mode, p.review_every, p.effort_mode, p.effort_fixed,
                       (SELECT COUNT(*) FROM workers w
                         WHERE w.project_id=p.id AND w.status='busy') AS running,
                       (SELECT COUNT(*) FROM tasks t
                         WHERE t.project_id=p.id AND t.status IN ('queued','backlog')) AS pending
                  FROM projects p
                 WHERE p.deleted_at IS NULL
                   AND EXISTS (SELECT 1 FROM tasks t
                                WHERE t.project_id=p.id AND t.status IN ('queued','backlog'))
                 ORDER BY running ASC, p.id ASC
                """
            ).fetchall()

            for p in candidates:
                pid = p["id"]
                limit = max(1, int(p["parallel_limit"] or 1))
                if int(p["running"] or 0) >= limit:
                    continue
                # Respect pause/stop state for this project.
                allowed, _ = control.is_allowed_to_start(pid)
                if not allowed:
                    continue
                # Atomically pick the first queued (or backlog) task.
                row = conn.execute(
                    """SELECT * FROM tasks
                        WHERE project_id=? AND status IN ('queued','backlog')
                        ORDER BY (status='queued') DESC, queue_order ASC,
                                 priority ASC, id ASC
                        LIMIT 1""",
                    (pid,),
                ).fetchone()
                if row is None:
                    continue
                conn.execute(
                    "UPDATE tasks SET status='in_progress', started_at=?, "
                    "worker_id=? WHERE id=? AND status IN ('queued','backlog')",
                    (time.time(), wid, row["id"]),
                )
                # Double-check we actually won the race (another worker might
                # have claimed it in between the SELECT and UPDATE).
                claimed = conn.execute(
                    "SELECT status, worker_id FROM tasks WHERE id=?", (row["id"],)
                ).fetchone()
                if claimed and claimed["worker_id"] == wid:
                    return dict(p), dict(row)
        return None

    # ---- task execution ----
    async def _run_task(self, wid: int, project: dict, task: dict) -> None:
        pid = project["id"]
        tid = task["id"]
        self._heartbeat(wid, "busy", pid, tid)
        await log_event(
            pid, tid, "task.started",
            {"title": task["title"], "worker_id": wid, "mode": task.get("mode")},
        )

        repo_path = project["path"]
        use_worktree = worktree.is_git_repo(repo_path)
        main_branch = (project.get("main_branch") or "main").strip() or "main"
        if use_worktree:
            main_branch = worktree.detect_main_branch(repo_path, fallback=main_branch)

        wt_path: str = repo_path
        branch: Optional[str] = None

        if use_worktree:
            try:
                wt_path, branch = worktree.create(repo_path, tid, main_branch)
            except worktree.WorktreeError as e:
                await self._finish_task(
                    tid, pid,
                    status="failed",
                    error=f"worktree error: {e}",
                    merge_status="worktree_error",
                )
                return

        # Build prompt & log path
        log_path = str(LOGS_DIR / f"task-{tid}.log")
        prompt = _build_prompt(task, project)

        timeout_min = _int_setting("task_timeout_minutes", _DEFAULT_TIMEOUT_MIN)
        try:
            result = await _claude_runner.run(
                prompt=prompt,
                cwd=wt_path,
                log_path=log_path,
                timeout_sec=max(60, timeout_min * 60),
                task_id=tid,
            )
        except Exception as e:  # noqa: BLE001
            if use_worktree and branch:
                worktree.remove(repo_path, wt_path, branch, ignore_errors=True)
            await self._finish_task(
                tid, pid,
                status="failed",
                error=f"claude runner crash: {e}",
                log_path=log_path,
                merge_status="skipped",
            )
            return

        # Record token usage regardless of success/failure.
        if result.input_tokens or result.output_tokens or result.cost_usd:
            try:
                import time as _time
                with db() as _conn:
                    _conn.execute(
                        "INSERT INTO token_usage"
                        "(task_id, project_id, input_tokens, output_tokens,"
                        " cached_tokens, cost_usd, ts) VALUES (?,?,?,?,?,?,?)",
                        (
                            tid, pid,
                            result.input_tokens, result.output_tokens,
                            result.cached_tokens, result.cost_usd,
                            _time.time(),
                        ),
                    )
            except Exception:
                pass

        ok = result.exit_code == 0 and not result.timed_out
        if not ok:
            if use_worktree and branch:
                worktree.remove(repo_path, wt_path, branch, ignore_errors=True)
            await self._finish_task(
                tid, pid,
                status="failed",
                exit_code=result.exit_code,
                stderr_tail=(result.stderr_tail or "")[-1500:],
                log_path=log_path,
                merge_status="skipped",
                error="timeout" if result.timed_out else f"exit={result.exit_code}",
            )
            return

        # Success path: commit + merge (if worktree) or mark done directly.
        if use_worktree and branch:
            await self._commit_and_merge(
                pid, tid, repo_path, wt_path, branch, main_branch, log_path
            )
        else:
            # Non-git project - just mark done; Claude wrote files directly.
            await self._finish_task(
                tid, pid,
                status="done",
                exit_code=0,
                log_path=log_path,
                merge_status="no_vcs",
            )

    async def _commit_and_merge(
        self,
        pid: int,
        tid: int,
        repo_path: str,
        wt_path: str,
        branch: str,
        main_branch: str,
        log_path: str,
    ) -> None:
        # Claude may have committed already; if not, we commit whatever was left.
        worktree.commit_all(wt_path, f"helm: task {tid}")
        ok, err = worktree.merge_back(repo_path, branch, main_branch)
        if ok:
            worktree.remove(repo_path, wt_path, branch, ignore_errors=True)
            await self._finish_task(
                tid, pid,
                status="done",
                exit_code=0,
                log_path=log_path,
                merge_status="merged",
                branch=branch,
            )
        else:
            # Conflict - leave worktree so the user can resolve.
            await self._finish_task(
                tid, pid,
                status="failed",
                exit_code=0,
                log_path=log_path,
                merge_status="conflict",
                merge_error=err or "merge conflict",
                worktree_path=wt_path,
                branch=branch,
                error="merge conflict",
            )

    async def _finish_task(self, tid: int, pid: int, **fields) -> None:
        now = time.time()
        sets = ["completed_at=?"]
        vals: list = [now]
        if "status" in fields:
            sets.append("status=?")
            vals.append(fields["status"])
        mapping = (
            "exit_code",
            "stderr_tail",
            "log_path",
            "merge_status",
            "merge_error",
            "worktree_path",
            "branch",
            "error",
        )
        for k in mapping:
            if k in fields:
                sets.append(f"{k}=?")
                vals.append(fields[k])

        # ── Stage 7: авто-саммари «что произошло» ──────────────────────────
        # Собираем компактный отчёт (хвост stdout Claude + git name-only + SHA
        # последнего коммита). Любая ошибка здесь игнорируется - саммари это
        # удобство, а не критический путь.
        try:
            from helm_core.services import task_summary as _ts

            # Для сбора нам нужна задача/проект. tid/pid уже есть, подтянем
            # минимальный контекст. Используем fields напрямую - там есть
            # log_path, worktree_path (если был), merge_status, error.
            with db() as conn:
                task_row = conn.execute(
                    "SELECT id, title, mode FROM tasks WHERE id=?", (tid,)
                ).fetchone()
                proj_row = conn.execute(
                    "SELECT id, name, path, main_branch FROM projects WHERE id=?",
                    (pid,),
                ).fetchone()
            if task_row and proj_row:
                wt_path = fields.get("worktree_path") or proj_row["path"]
                base_branch = (proj_row["main_branch"] or "main").strip() or "main"
                bundle = _ts.build_summary(
                    status=fields.get("status", "done"),
                    task=dict(task_row),
                    project=dict(proj_row),
                    log_path=fields.get("log_path"),
                    wt_path=wt_path,
                    base_branch=base_branch,
                    merge_status=fields.get("merge_status"),
                    error=fields.get("error"),
                )
                sets.extend(
                    ["summary=?", "changed_files=?", "commit_sha=?", "commit_msg=?"]
                )
                vals.extend([
                    bundle["summary"],
                    bundle["changed_files"],
                    bundle["commit_sha"],
                    bundle["commit_msg"],
                ])
        except Exception as e:  # noqa: BLE001
            # Не валим _finish_task из-за саммари. Пишем событие, чтобы было видно.
            try:
                await log_event(
                    pid, tid, "task.summary_failed", {"error": str(e)[:400]}
                )
            except Exception:
                pass

        # Clear worker lock on completion so the slot is free next poll.
        sets.append("worker_id=NULL")
        vals.append(tid)
        with db() as conn:
            conn.execute(
                f"UPDATE tasks SET {', '.join(sets)} WHERE id=?", tuple(vals)
            )
        await log_event(
            pid, tid, "task.finished",
            {k: fields.get(k) for k in ("status", "merge_status", "exit_code", "error")},
        )

        # Review-mode: if the project is in review mode and we've just finished
        # the Nth task since the last review gate - pause the project and flag
        # it for human review.
        try:
            await self._maybe_trigger_review(pid)
        except Exception as e:  # noqa: BLE001
            # never let review logic crash the worker
            try:
                await log_event(
                    pid, None, "review.check_failed", {"error": str(e)[:400]}
                )
            except Exception:
                pass

        # Per-task report → TG review chat (best-effort, no crash on failure).
        try:
            await self._send_task_review(
                tid, pid,
                fields.get("status", "done"),
                fields.get("error", ""),
            )
        except Exception as e:  # noqa: BLE001
            try:
                await log_event(
                    pid, tid, "task.tg_report_failed", {"error": str(e)[:400]}
                )
            except Exception:
                pass

        # Auto-status: if all tasks of the project are done (no backlog/queued/
        # in_progress) - flip project_status to 'in_review' and ping TG. Doesn't
        # touch projects already in 'in_review', 'ready' or 'archived'.
        try:
            await self._maybe_auto_in_review(pid)
        except Exception as e:  # noqa: BLE001
            try:
                await log_event(
                    pid, None, "project.auto_review_failed", {"error": str(e)[:400]}
                )
            except Exception:
                pass

    async def _send_task_review(self, tid: int, pid: int, status: str, error: str) -> None:
        """Send per-task completion report to TG review chat (best-effort)."""
        from helm_core.services.tg_review import build_task_report, send_review_report

        with db() as conn:
            task_row = conn.execute(
                "SELECT title, commit_sha, commit_msg, changed_files FROM tasks WHERE id=?",
                (tid,),
            ).fetchone()
            proj_row = conn.execute(
                "SELECT name FROM projects WHERE id=?", (pid,)
            ).fetchone()
        if not task_row or not proj_row:
            return
        msg = build_task_report(
            task_id=tid,
            task_title=task_row["title"] or "",
            project_name=proj_row["name"] or "",
            status=status,
            commit_sha=task_row["commit_sha"] or "",
            commit_msg=task_row["commit_msg"] or "",
            changed_files_json=task_row["changed_files"] or "",
            error=error or "",
        )
        await asyncio.to_thread(send_review_report, msg, pid)

    async def _maybe_auto_in_review(self, pid: int) -> None:
        """Flip project_status -> 'in_review' when every task is in a terminal state
        and at least one task is done. Sends a TG notification on transition.
        No-op if the project is already in_review/ready/archived."""
        with db() as conn:
            proj = conn.execute(
                "SELECT name, project_status FROM projects "
                "WHERE id=? AND deleted_at IS NULL",
                (pid,),
            ).fetchone()
            if not proj:
                return
            current = (proj["project_status"] or "planned").strip()
            if current in ("in_review", "ready", "archived"):
                return
            counts = conn.execute(
                """SELECT
                    SUM(status IN ('backlog','queued','in_progress')) AS open_cnt,
                    SUM(status='done') AS done_cnt,
                    SUM(status='failed') AS failed_cnt,
                    COUNT(*) AS total
                FROM tasks WHERE project_id=?""",
                (pid,),
            ).fetchone()
            open_cnt = int(counts["open_cnt"] or 0)
            done_cnt = int(counts["done_cnt"] or 0)
            failed_cnt = int(counts["failed_cnt"] or 0)
            total = int(counts["total"] or 0)
            if total == 0 or open_cnt > 0 or done_cnt == 0:
                return
            conn.execute(
                "UPDATE projects SET project_status='in_review' WHERE id=?", (pid,)
            )
        await log_event(
            pid, None, "project.auto_in_review",
            {"done": done_cnt, "failed": failed_cnt, "total": total, "from": current},
        )
        # Fire TG review notification (best-effort, swallows errors).
        try:
            import json as _json
            import urllib.request as _urlreq
            from helm_core import settings_store
            ts = time.strftime("%H:%M")
            project_name = proj["name"] or f"#{pid}"
            text = "\n".join([
                f"🟡 <b>Проект готов к ревью</b> [{ts}]",
                f"Проект: <b>{project_name}</b> (#{pid})",
                f"✅ {done_cnt} выполнено" + (f" · ❌ {failed_cnt} упало" if failed_cnt else ""),
                "",
                "Все задачи закрыты. Жми кнопки ниже или ответь текстом - это станет директивой.",
            ])
            buttons = [[
                {"text": "✅ Принять (готово)", "callback_data": f"rev:approve:{pid}"},
                {"text": "↩ Заново",            "callback_data": f"rev:retry:{pid}"},
            ], [
                {"text": "🗂 В архив", "callback_data": f"rev:archive:{pid}"},
            ]]
            token = str(settings_store.get("tg_token") or "").strip()
            chat = str(settings_store.get("tg_review_chat") or "").strip()
            if token and chat:
                body = {
                    "chat_id": chat,
                    "text": text[:3800],
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "reply_markup": {"inline_keyboard": buttons},
                }
                def _send():
                    try:
                        req = _urlreq.Request(
                            f"https://api.telegram.org/bot{token}/sendMessage",
                            data=_json.dumps(body).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with _urlreq.urlopen(req, timeout=10):
                            pass
                    except Exception:
                        pass
                await asyncio.to_thread(_send)
        except Exception as e:  # noqa: BLE001
            await log_event(pid, None, "project.tg_notify_failed", {"error": str(e)[:400]})

    async def _maybe_trigger_review(self, pid: int) -> None:
        """Pause the project after review_every done/failed tasks in 'review' run_mode."""
        with db() as conn:
            proj = conn.execute(
                "SELECT run_mode, review_every, name FROM projects "
                "WHERE id=? AND deleted_at IS NULL",
                (pid,),
            ).fetchone()
            if not proj or (proj["run_mode"] or "autopilot") != "review":
                return
            every = max(1, int(proj["review_every"] or 10))
            last_review = conn.execute(
                "SELECT COALESCE(MAX(timestamp), 0) AS ts FROM events "
                "WHERE project_id=? AND type='project.review_requested'",
                (pid,),
            ).fetchone()
            ts_since = float(last_review["ts"] or 0.0)
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM tasks "
                "WHERE project_id=? AND status IN ('done','failed') "
                "AND COALESCE(completed_at, 0) > ?",
                (pid, ts_since),
            ).fetchone()
            done_since = int(count["c"] or 0)
        if done_since < every:
            return
        try:
            control.pause(pid, reason=f"review: {done_since} задач сделано, нужен обзор")
        except Exception as e:  # noqa: BLE001
            await log_event(
                pid, None, "review.pause_failed", {"error": str(e)[:400]}
            )
            return
        await log_event(
            pid, None, "project.review_requested",
            {"tasks_since_last_review": done_since, "threshold": every},
        )

    async def cancel_task(self, tid: int) -> bool:
        """Kill the subprocess running task `tid` and reset it to 'queued'.

        Returns True if the task was found and cancelled, False otherwise.
        """
        from helm_core.services.claude_runner import _PROC_REGISTRY

        proc = _PROC_REGISTRY.get(tid)
        if proc is not None:
            try:
                if sys.platform == "win32":
                    proc.kill()
                else:
                    import signal as _signal
                    try:
                        proc.send_signal(_signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            except Exception:
                pass

        with db() as conn:
            r = conn.execute(
                "SELECT project_id, status FROM tasks WHERE id=?", (tid,)
            ).fetchone()
            if not r:
                return False
            conn.execute(
                "UPDATE tasks SET status='queued', started_at=NULL, worker_id=NULL "
                "WHERE id=? AND status='in_progress'",
                (tid,),
            )

        if r:
            try:
                await log_event(
                    r["project_id"], tid, "task.cancelled",
                    {"by": "user", "was": r["status"]},
                )
            except Exception:
                pass

        return True


# Singleton
POOL = WorkerPool()
