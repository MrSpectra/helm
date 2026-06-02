"""Shared process management utilities."""
from __future__ import annotations


def is_pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        import psutil
        return psutil.pid_exists(pid)
    except ImportError:
        pass
    try:
        import os
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False
    except Exception:
        return False


def kill_pid(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        import os, signal
        os.kill(pid, signal.SIGTERM)
        return True
    except Exception:
        return False
