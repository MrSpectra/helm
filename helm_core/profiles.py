"""Preset bundles of loop-limit values.

Applying a profile is just "write these keys to settings". Profiles themselves
live in code (not DB) so we can ship sensible defaults and let users override
any individual knob afterwards via PATCH /settings.
"""
from __future__ import annotations

from typing import Any

from helm_core import settings_store

PROFILES: dict[str, dict[str, Any]] = {
    "strict": {
        "max_iterations_per_task": 3,
        "max_failures_before_pause": 2,
        "max_tasks_per_hour": 10,
        "cooldown_after_failure_seconds": 120,
        "task_timeout_minutes": 15,
    },
    "balanced": {
        "max_iterations_per_task": 10,
        "max_failures_before_pause": 5,
        "max_tasks_per_hour": 30,
        "cooldown_after_failure_seconds": 30,
        "task_timeout_minutes": 30,
    },
    "fast": {
        "max_iterations_per_task": 20,
        "max_failures_before_pause": 10,
        "max_tasks_per_hour": 0,  # no rate limit
        "cooldown_after_failure_seconds": 0,
        "task_timeout_minutes": 60,
    },
    "unlimited": {
        "max_iterations_per_task": 0,
        "max_failures_before_pause": 0,
        "max_tasks_per_hour": 0,
        "cooldown_after_failure_seconds": 0,
        "task_timeout_minutes": 0,
    },
}


def names() -> list[str]:
    return list(PROFILES.keys())


def describe() -> list[dict]:
    return [{"name": n, "values": v} for n, v in PROFILES.items()]


def apply(name: str) -> dict:
    if name not in PROFILES:
        raise ValueError(f"unknown profile: {name}")
    values = PROFILES[name]
    for k, v in values.items():
        settings_store.set(k, v)
    return {"profile": name, "applied": values}
