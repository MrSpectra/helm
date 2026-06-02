"""helm-core — local orchestrator for autonomous Claude Code sessions.

Entry points:
    python -m helm_core           — starts uvicorn on 127.0.0.1:7777
    from helm_core import app     — FastAPI instance (for mounting / testing)
"""
from __future__ import annotations

from helm_core.app import app
from helm_core.config import DB_PATH, HELM_VERSION

__all__ = ["app", "DB_PATH", "HELM_VERSION"]
