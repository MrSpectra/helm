"""Dev-mode hot-reload: watches web/src/ for .jsx changes and emits SSE file_changed event.
Only active when HELM_DEV=1 env var is set.
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

_DEV_MODE = os.environ.get("HELM_DEV", "").strip() == "1"


async def file_watcher() -> None:
    if not _DEV_MODE:
        return

    try:
        from helm_core.config import WEB_DIR
    except Exception:
        return

    watch_dir = WEB_DIR / "src"
    if not watch_dir.exists():
        return

    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError:
        print("[file_watcher] watchdog not installed, skipping dev hot-reload")
        return

    # Use bus.publish directly - the correct way to push SSE events in helm_core
    try:
        from helm_core.events import bus
    except Exception as e:
        print(f"[file_watcher] cannot import event bus: {e}, hot-reload disabled")
        return

    changed: list[str] = []

    class _Handler(FileSystemEventHandler):
        def on_modified(self, event):
            if not event.is_directory and str(event.src_path).endswith(".jsx"):
                changed.append(Path(event.src_path).name)

    observer = Observer()
    observer.schedule(_Handler(), str(watch_dir), recursive=True)
    observer.start()
    print(f"[file_watcher] watching {watch_dir} (HELM_DEV=1)")

    try:
        while True:
            await asyncio.sleep(0.5)
            if changed:
                files = list(set(changed))
                changed.clear()
                try:
                    await bus.publish({
                        "type": "file_changed",
                        "payload": {"files": files},
                        "ts": time.time(),
                    })
                except Exception as e:
                    print(f"[file_watcher] publish failed: {e}")
    finally:
        observer.stop()
        observer.join()
