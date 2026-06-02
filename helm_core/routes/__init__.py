"""Router aggregation.

Each sub-module exports a ``router = APIRouter(...)``. ``register_routes(app)``
below wires them all into the main FastAPI instance.

Resilient to failures: if one module fails to import, it is logged and skipped -
the rest still come up. This prevents a typo in one route from breaking the whole
server and returning ERR_CONNECTION_REFUSED on the frontend.

Registration status is stored in ``ROUTES_STATUS`` and exposed via
``GET /health/routes`` (see routes/health.py).
"""
from __future__ import annotations

import importlib
import time
import traceback
from typing import Any, Dict, List

from fastapi import APIRouter, FastAPI

# Order only affects OpenAPI docs, not routing.
_MODULE_NAMES: List[str] = [
    "health",
    "projects",
    "projects_archive",
    "settings",
    "profiles",
    "control",
    "rate_limit",
    "directives",
    "tasks",
    "task_actions",
    "bugs",
    "lessons",
    "notes",
    "activity",
    "files",
    "project_actions",
    "project_recap",
    "ingest",
    "commits",
    "sessions",
    "backup",
    "events",
    "feed",
    "search",
    "metrics",
    "digest_stats",
    "inbox",
    "desktop",
    "shutdown",
    "workers",
    "improve",
    "edits",
    "restart",
    "github_finalize",
    "reviews",
    "scope",
    "clients",
    "deadlines",
    "crypto",
    "crypto_coins",
    "crypto_prices",
    "claude_usage",
    "token_stats",
]

# Global status of all registered modules. Filled in register_routes(),
# read in /health/routes.
ROUTES_STATUS: Dict[str, Any] = {
    "registered_at": None,
    "total": 0,
    "ok": [],
    "failed": [],
}


def register_routes(app: FastAPI) -> None:
    ok: List[str] = []
    failed: List[Dict[str, str]] = []
    for name in _MODULE_NAMES:
        try:
            mod = importlib.import_module(f"helm_core.routes.{name}")
            router = getattr(mod, "router", None)
            if not isinstance(router, APIRouter):
                msg = f"{name}.router is missing or not APIRouter"
                print(f"[routes] WARN: {msg}, skipping")
                failed.append({"name": name, "error": msg, "traceback": ""})
                continue
            app.include_router(router)
            ok.append(name)
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc()
            print(f"[routes] ERROR: failed to register {name!r}: {e}")
            print(tb)
            failed.append({"name": name, "error": str(e), "traceback": tb})

    ROUTES_STATUS["registered_at"] = time.time()
    ROUTES_STATUS["total"] = len(_MODULE_NAMES)
    ROUTES_STATUS["ok"] = ok
    ROUTES_STATUS["failed"] = failed

    if failed:
        broken = ", ".join(f["name"] for f in failed)
        print(f"[routes] WARN: skipped broken modules: {broken}")
    else:
        print(f"[routes] OK: {len(_MODULE_NAMES)} modules registered")
