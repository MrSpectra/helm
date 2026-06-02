"""Typed runtime settings - single source of truth.

All runtime-tunable knobs live in the ``settings`` SQLite table. This module
exposes a typed API with schema-backed defaults and (at startup) seeds missing
keys from equivalent ENV vars so deployments that rely on HELM_* env vars keep
working. After seeding, the DB is authoritative - UI writes via PATCH /settings
and services read with ``settings_store.get(key)``.

Adding a new setting:
    1. Append a ``Setting`` entry to ``_SCHEMA`` below.
    2. If a matching ENV var exists, list it in ``env_names`` so the first run
       will copy the value over.
    3. Add a field to ``SettingsUpdate`` in ``models.py``.
    4. Read it anywhere with ``settings_store.get("my_key")``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Literal

from helm_core.db import db, get_setting, set_setting

TypeTag = Literal["str", "int", "bool", "float"]


@dataclass(frozen=True)
class Setting:
    key: str
    type: TypeTag
    default: Any
    description: str = ""
    secret: bool = False  # hide in GET /settings response unless explicitly requested
    env_names: tuple[str, ...] = field(default_factory=tuple)


# Authoritative registry of runtime settings.
_SCHEMA: tuple[Setting, ...] = (
    Setting(
        key="projects_base_dir",
        type="str",
        default="",
        description="Папка, куда по умолчанию складываются новые проекты.",
    ),
    Setting(
        key="claude_instructions",
        type="str",
        default="",
        description="Дополнительные инструкции, подмешиваемые в промт Claude.",
    ),
    Setting(
        key="task_timeout_minutes",
        type="int",
        default=30,
        description="Сколько минут задача может висеть in_progress до авто-фейла.",
        env_names=("HELM_TASK_TIMEOUT_MINUTES",),
    ),
    Setting(
        key="activity_retention_days",
        type="int",
        default=30,
        description="Через сколько дней удалять записи из activity.",
        env_names=("HELM_ACTIVITY_RETENTION_DAYS",),
    ),
    Setting(
        key="tg_token",
        type="str",
        default="",
        description="Telegram Bot API token для алертов.",
        secret=True,
        env_names=("HELM_TG_TOKEN",),
    ),
    Setting(
        key="tg_chat",
        type="str",
        default="",
        description="Telegram chat_id получателя алертов.",
        env_names=("HELM_TG_CHAT",),
    ),
    Setting(
        key="tg_review_chat",
        type="str",
        default="",
        description="Telegram chat_id ревью-канала - отдельный чат для отчётов после завершения сессий.",
        env_names=("HELM_TG_REVIEW_CHAT",),
    ),
    Setting(
        key="anthropic_key",
        type="str",
        default="",
        description="API-ключ Anthropic для автосаммари сессий.",
        secret=True,
        env_names=("HELM_ANTHROPIC_KEY", "ANTHROPIC_API_KEY"),
    ),
    # ─── Loop limits (Stage 2.4) ───────────────────────────────
    Setting(
        key="max_iterations_per_task",
        type="int",
        default=10,
        description="Максимум agentic-итераций на одну задачу.",
    ),
    Setting(
        key="max_failures_before_pause",
        type="int",
        default=5,
        description="Авто-пауза проекта после N фейлов подряд (0 = выкл).",
    ),
    Setting(
        key="max_tasks_per_hour",
        type="int",
        default=0,
        description="Rate-limit на старты задач в проекте (0 = без лимита).",
    ),
    Setting(
        key="cooldown_after_failure_seconds",
        type="int",
        default=30,
        description="Пауза после упавшей задачи перед выдачей следующей.",
    ),
    # ─── Rate-limit tracking (Stage 4.5) ───────────────────────
    Setting(
        key="respect_rate_limits",
        type="bool",
        default=True,
        description="Детектировать rate-limit Claude и ждать ресета. Выкл = игнорировать (работать до упора).",
    ),
    Setting(
        key="allow_over_limit",
        type="bool",
        default=False,
        description="Временный override: разрешить работу даже при активном rate-limit.",
    ),
    Setting(
        key="rate_limit_check_interval_sec",
        type="int",
        default=3600,
        description="Как часто проверять прошёл ли ресет лимита (секунд). Мин 60.",
    ),
    # ─── Stage 5 - embedded parallel executor ──────────────────
    Setting(
        key="parallel_enabled",
        type="bool",
        default=True,
        description="Встроенный executor работает внутри Helm. Выкл = только старый запуск через helm-work.bat.",
        env_names=("HELM_PARALLEL_ENABLED",),
    ),
    Setting(
        key="max_parallel_tasks_global",
        type="int",
        default=3,
        description="Жёсткий потолок параллельных задач во всей системе (сумма по всем проектам).",
        env_names=("HELM_MAX_PARALLEL",),
    ),
    Setting(
        key="worker_poll_interval_sec",
        type="int",
        default=3,
        description="Как часто воркер проверяет очередь задач (секунд).",
    ),
    # ─── Plan usage tracking ────────────────────────────────────
    Setting(
        key="cost_limit_usd",
        type="float",
        default=0.0,
        description=(
            "Лимит стоимости за 5-часовое окно в USD (API-equivalent). "
            "Используется для расчёта USE% в хедере. "
            "0 = не задан (показывается сырая стоимость $X.XX). "
            "Для Claude Max 5x рекомендуется ~5.0"
        ),
    ),
    Setting(
        key="pro_5h_budget_usd",
        type="float",
        default=5.0,
        description=(
            "Бюджет одного 5-часового окна Claude Pro/Max в USD-equivalent. "
            "Используется для расчёта USE% в хедере на основе локального парса "
            "~/.claude/projects/. Для Pro обычно ~5, для Max 5x ~25, для Max 20x ~100. "
            "Подбирается эмпирически - когда реально упираешься в лимит, текущий "
            "used_usd и есть твой бюджет."
        ),
    ),
    Setting(
        key="claude_projects_dir",
        type="str",
        default="",
        description=(
            "Путь к ~/.claude/projects/. Пусто = автоопределение (USERPROFILE/.claude/projects). "
            "Меняй только если Claude Code хранит сессии в нестандартной папке."
        ),
    ),
    # ─── Stage 6.5 - smart ingest routing ──────────────────────
    Setting(
        key="ingest_auto_detect_self",
        type="bool",
        default=True,
        description=(
            "Автоматически направлять импорт в Helm self-проект, если текст "
            "явно про сам Helm (helm_core, worker_pool, /projects, миграции БД и т.п.)."
        ),
    ),
    Setting(
        key="ingest_add_verify_task",
        type="bool",
        default=True,
        description=(
            "В конце каждого ингеста автоматически добавлять финальную задачу "
            "«проверить всё и синхронизировать» (verify+sync)."
        ),
    ),
    Setting(
        key="archive_dir",
        type="str",
        default="",
        description=(
            "Папка локального архива проектов. Кнопка «🗂 в архив» в истории "
            "кладёт сюда zip-копию проекта, группируя по первому слову имени "
            "и автоинкрементируя версию (v1, v2, v3...). Пусто = ~/HelmArchive."
        ),
        env_names=("HELM_ARCHIVE_DIR",),
    ),
    # ─── Crypto module - free-cash budget tracking ─────────────
    Setting(
        key="crypto_free_budget_czk",
        type="float",
        default=0.0,
        description="Free cash available for crypto positions, in CZK.",
    ),
    Setting(
        key="crypto_free_budget_usd",
        type="float",
        default=0.0,
        description="Free cash available for crypto positions, in USD.",
    ),
    Setting(
        key="crypto_free_budget_updated_at",
        type="int",
        default=0,
        description="Unix timestamp of the last free-budget update.",
    ),
    Setting(
        key="dev_autoreload",
        type="bool",
        default=True,
        description="DEV: авто хард-рестарт сервера при изменении кода helm_core/*.py. Выключи на проде.",
        env_names=("HELM_AUTORELOAD",),
    ),
)

_BY_KEY: dict[str, Setting] = {s.key: s for s in _SCHEMA}


def _cast(spec: Setting, raw: str) -> Any:
    if spec.type == "str":
        return raw
    if spec.type == "int":
        try:
            return int(raw)
        except (TypeError, ValueError):
            return spec.default
    if spec.type == "float":
        try:
            return float(raw)
        except (TypeError, ValueError):
            return spec.default
    if spec.type == "bool":
        return str(raw).strip().lower() in {"1", "true", "yes", "on"}
    return raw  # pragma: no cover - unknown types are stored as-is


def _serialize(spec: Setting, value: Any) -> str:
    if spec.type == "bool":
        return "1" if bool(value) else "0"
    return str(value)


def schema() -> list[dict[str, Any]]:
    """Return the public schema (used by UI to render the settings form)."""
    return [
        {
            "key": s.key,
            "type": s.type,
            "default": s.default,
            "description": s.description,
            "secret": s.secret,
        }
        for s in _SCHEMA
    ]


def get(key: str) -> Any:
    """Return a typed setting value (or its default if unset)."""
    spec = _BY_KEY.get(key)
    if spec is None:
        # Unknown key - fall back to raw string (no default available).
        return get_setting(key) or None
    raw = get_setting(key, "")
    if raw == "":
        return spec.default
    return _cast(spec, raw)


def set(key: str, value: Any) -> None:  # noqa: A001 - intentional shadow of builtin
    """Persist a setting, coercing to the registered type."""
    spec = _BY_KEY.get(key)
    if spec is None:
        set_setting(key, "" if value is None else str(value))
        return
    set_setting(key, _serialize(spec, value))


def get_all(*, include_secrets: bool = False) -> dict[str, Any]:
    """Return all known settings as a typed dict."""
    out: dict[str, Any] = {}
    with db() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    stored = {r["key"]: r["value"] for r in rows}
    for spec in _SCHEMA:
        raw = stored.get(spec.key, "")
        val = _cast(spec, raw) if raw != "" else spec.default
        if spec.secret and not include_secrets:
            # Don't leak the actual value - show whether it's set.
            out[spec.key] = "***set***" if raw else ""
        else:
            out[spec.key] = val
    # Include any legacy keys present in DB that aren't in the schema.
    for k, v in stored.items():
        if k not in _BY_KEY:
            out[k] = v
    return out


def seed_from_env() -> list[str]:
    """Populate missing settings from matching ENV vars. Returns list of seeded keys."""
    seeded: list[str] = []
    with db() as conn:
        rows = conn.execute("SELECT key FROM settings").fetchall()
    known = {r["key"] for r in rows}
    for spec in _SCHEMA:
        if spec.key in known:
            continue
        env_value = ""
        for env_name in spec.env_names:
            env_value = os.environ.get(env_name, "")
            if env_value:
                break
        if env_value:
            set_setting(spec.key, env_value)
            seeded.append(spec.key)
    return seeded
