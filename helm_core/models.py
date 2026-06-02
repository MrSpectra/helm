"""Pydantic request/response models shared across routes."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel


class ProjectIn(BaseModel):
    name: str
    path: Optional[str] = None  # if blank - synthesised from settings.projects_base_dir
    repo_url: Optional[str] = None
    vision: Optional[str] = ""
    # Auto-создание GitHub-репо при создании проекта.
    # None → брать из settings.gh_autocreate_on_new_project (default: True).
    # True/False - форсируем (можно выключить для конкретного вызова).
    auto_github: Optional[bool] = None
    # Приватный ли репо при авто-создании.
    # None → брать из settings.gh_default_private (default: True).
    github_private: Optional[bool] = None
    # Префикс для имени репо. Итоговое имя = f"{prefix}{project.name_slug}".
    # None → берём из settings.gh_repo_prefix (default: "helm-").
    github_prefix: Optional[str] = None


class SettingsUpdate(BaseModel):
    """Partial update - only non-None fields are persisted."""

    projects_base_dir: Optional[str] = None
    claude_instructions: Optional[str] = None
    task_timeout_minutes: Optional[int] = None
    activity_retention_days: Optional[int] = None
    tg_token: Optional[str] = None
    tg_chat: Optional[str] = None
    tg_review_chat: Optional[str] = None
    anthropic_key: Optional[str] = None
    # Stage 2.4 - loop limits
    max_iterations_per_task: Optional[int] = None
    max_failures_before_pause: Optional[int] = None
    max_tasks_per_hour: Optional[int] = None
    cooldown_after_failure_seconds: Optional[int] = None
    # Stage 4.5 - rate-limit tracking
    respect_rate_limits: Optional[bool] = None
    allow_over_limit: Optional[bool] = None
    rate_limit_check_interval_sec: Optional[int] = None
    # Stage 5 - embedded parallel executor
    parallel_enabled: Optional[bool] = None
    max_parallel_tasks_global: Optional[int] = None
    worker_poll_interval_sec: Optional[int] = None
    # Stage 6.5 - smart ingest routing
    ingest_auto_detect_self: Optional[bool] = None
    ingest_add_verify_task: Optional[bool] = None
    archive_dir: Optional[str] = None
    # Plan usage tracking
    cost_limit_usd: Optional[float] = None
    pro_5h_budget_usd: Optional[float] = None
    claude_projects_dir: Optional[str] = None
    # DEV - авто хард-рестарт при изменении кода
    dev_autoreload: Optional[bool] = None


class ProfileApply(BaseModel):
    """Apply a preset bundle of limit values."""

    profile: str  # e.g. "strict" | "balanced" | "fast" | "unlimited"


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    path: Optional[str] = None
    repo_url: Optional[str] = None
    vision: Optional[str] = None
    parallel_limit: Optional[int] = None  # 1..N parallel tasks for this project
    main_branch: Optional[str] = None
    # Stage 6 - per-project run settings (START popover)
    run_mode: Optional[str] = None  # autopilot|review|full
    review_every: Optional[int] = None  # tasks between auto-pauses in review mode
    effort_mode: Optional[str] = None  # auto|fixed
    effort_fixed: Optional[str] = None  # low|medium|high (when effort_mode='fixed')
    # Bug #15 / Task #10079 - project status
    project_status: Optional[Literal["planned", "in_review", "ready", "archived"]] = None


class TaskIn(BaseModel):
    project_id: int
    title: str
    description: str = ""
    priority: int = 3
    mode: str = "hybrid"
    acceptance: str = ""
    depends_on: str = ""
    skill_hint: Optional[str] = "implement"  # design|implement|debug|verify|refactor


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[int] = None
    status: Optional[str] = None
    mode: Optional[str] = None
    acceptance: Optional[str] = None
    depends_on: Optional[str] = None
    queue_order: Optional[int] = None
    error: Optional[str] = None
    branch: Optional[str] = None
    pr_url: Optional[str] = None
    skill_hint: Optional[str] = None


class BugIn(BaseModel):
    title: str
    description: str = ""
    priority: str = "medium"  # critical|high|medium|low
    project_name: str = ""
    source: str = "tgbot"
    bot_bug_id: Optional[int] = None


class ReviewIn(BaseModel):
    """Создание новой правки в проекте."""
    title: str = ""
    body: str
    auto_run: bool = False  # если True - сразу запускаем Claude


class ReviewUpdate(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    status: Optional[str] = None
    # ручной ре-запуск с дополнительным уточнением
    extra_instruction: Optional[str] = None


class ReorderIn(BaseModel):
    ordered_ids: list[int]


class EventIn(BaseModel):
    project_id: Optional[int] = None
    task_id: Optional[int] = None
    type: str
    payload: dict = {}


class CommitIn(BaseModel):
    project_id: int
    task_id: Optional[int] = None
    sha: str
    message: str
    files: int = 0
    insertions: int = 0
    deletions: int = 0


class IngestIn(BaseModel):
    project_id: Optional[int] = None
    project_name: Optional[str] = None
    text: str
    default_priority: int = 3
    default_mode: str = "hybrid"
    smart_split: Optional[bool] = False  # opt-in: ask Claude CLI to decompose
    use_planner: Optional[bool] = False  # alias for smart_split (GSD-style naming)


class SessionIn(BaseModel):
    project_id: int


class SessionClose(BaseModel):
    tasks_done: int = 0
    tasks_failed: int = 0
    summary: str = ""


class LessonIn(BaseModel):
    project_id: int
    task_id: Optional[int] = None
    content: str  # 1-3 sentences, project-specific lesson learned


class NoteIn(BaseModel):
    project_id: int
    task_id: Optional[int] = None
    title: str = ""
    body: str = ""
    kind: str = "note"


class NoteUpdate(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    kind: Optional[str] = None
    task_id: Optional[int] = None


class QuickNoteIn(BaseModel):
    title: str = ""
    body: str


class ActivityIn(BaseModel):
    project_id: int
    task_id: Optional[int] = None
    step: int = 0
    kind: str  # plan|read|edit|run|test|commit|think|error
    summary: str  # ≤120 chars, enforced on insert
    details: Optional[str] = ""


class ControlAction(BaseModel):
    """Request body for POST /control/{pause|resume|stop-after-current}.

    ``project_id = 0`` (or None) targets the global switch.
    """

    project_id: Optional[int] = 0
    reason: Optional[str] = ""


class DirectiveIn(BaseModel):
    """New ad-hoc instruction for the loop to pick up on the next iteration."""

    project_id: Optional[int] = None  # None = global
    text: str
    priority: Optional[str] = "steer"  # nudge|steer|hard_stop
    ttl_seconds: Optional[int] = None  # None = never expires


class DirectiveUpdate(BaseModel):
    text: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None