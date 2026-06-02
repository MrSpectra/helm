"""Drop-folder ingest: .md/.txt/.json in core/inbox → auto-create tasks.

Uses watchdog for event-driven pickup when available; otherwise falls back to
a cheap mtime poll on the directory.
"""
from __future__ import annotations

import asyncio
import time
import traceback
from pathlib import Path

from helm_core.config import INBOX_DIR, INBOX_DONE
from helm_core.db import db
from helm_core.services.ingest import do_ingest

INBOX_EXTS = {".md", ".txt", ".json"}


try:
    from watchdog.events import FileSystemEventHandler as _FSHandler
    from watchdog.observers import Observer as _Observer

    HAS_WATCHDOG = True
except Exception:  # noqa: BLE001
    HAS_WATCHDOG = False
    _Observer = None  # type: ignore[assignment]
    _FSHandler = None  # type: ignore[assignment]


def parse_inbox_file(path: Path) -> tuple[str, str]:
    """Return (project_name, text). Name = first '# ' line or the filename stem."""
    raw = path.read_text(encoding="utf-8", errors="ignore")
    lines = raw.splitlines()
    name = ""
    body_start = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            name = s.lstrip("#").strip()
            body_start = i + 1
        break
    if not name:
        name = path.stem.replace("_", " ").replace("-", " ").strip()
    body = "\n".join(lines[body_start:]).strip() or raw.strip()
    return name[:60], body


async def process_inbox_file(path: Path) -> None:
    try:
        name, body = parse_inbox_file(path)
        if not body.strip():
            print(f"[inbox] {path.name}: пустое тело — пропускаю")
            return
        with db() as conn:
            existing = conn.execute(
                "SELECT id FROM projects WHERE name=?", (name,)
            ).fetchone()
        if existing:
            result = await do_ingest(project_id=existing["id"], project_name=None, text=body)
        else:
            result = await do_ingest(project_id=None, project_name=name, text=body)
        dest = INBOX_DONE / f"{int(time.time())}__{path.name}"
        path.rename(dest)
        print(
            f"[inbox] ✅ {path.name} → проект '{result['project_name']}' "
            f"(#{result['project_id']}), задач: {result['total']}"
        )
    except Exception as e:  # noqa: BLE001
        print(f"[inbox] ❌ ERROR on {path.name}: {type(e).__name__}: {e}")
        traceback.print_exc()
        try:
            path.rename(path.with_suffix(path.suffix + ".failed"))
        except Exception:
            pass


async def scan_inbox_once(retry_failed: bool = True) -> list[str]:
    """Scan inbox. If retry_failed — rename any *.failed back and retry."""
    processed: list[str] = []
    try:
        if retry_failed:
            for p in list(INBOX_DIR.iterdir()):
                if p.is_file() and p.name.endswith(".failed"):
                    try:
                        original = p.with_name(p.name[: -len(".failed")])
                        p.rename(original)
                    except Exception:
                        pass
        for p in sorted(INBOX_DIR.iterdir()):
            if p.is_file() and p.suffix.lower() in INBOX_EXTS:
                await process_inbox_file(p)
                processed.append(p.name)
    except Exception as e:  # noqa: BLE001
        print(f"[inbox] scan error: {e}")
    return processed


async def inbox_watcher() -> None:
    """Runs forever: picks up new/changed files in INBOX_DIR."""
    # initial sweep — handle any files already present at startup
    await scan_inbox_once()

    if HAS_WATCHDOG:
        assert _Observer is not None and _FSHandler is not None
        loop = asyncio.get_running_loop()
        trigger = asyncio.Event()

        class _H(_FSHandler):  # type: ignore[misc,valid-type]
            def on_created(self, event):
                if not event.is_directory:
                    loop.call_soon_threadsafe(trigger.set)

            def on_modified(self, event):
                if not event.is_directory:
                    loop.call_soon_threadsafe(trigger.set)

            def on_moved(self, event):
                loop.call_soon_threadsafe(trigger.set)

        obs = _Observer()
        obs.schedule(_H(), str(INBOX_DIR), recursive=False)
        obs.start()
        print(f"[inbox] watching {INBOX_DIR} (watchdog)")
        try:
            while True:
                await trigger.wait()
                trigger.clear()
                await asyncio.sleep(0.4)  # let the file finish writing
                await scan_inbox_once()
        finally:
            obs.stop()
            obs.join()
    else:
        print(
            f"[inbox] watching {INBOX_DIR} (mtime fallback — "
            f"установи watchdog для мгновенности)"
        )
        last_mtime = 0.0
        while True:
            try:
                m = INBOX_DIR.stat().st_mtime
                if m != last_mtime:
                    last_mtime = m
                    await asyncio.sleep(0.3)
                    await scan_inbox_once()
            except Exception as e:  # noqa: BLE001
                print(f"[inbox] watcher error: {e}")
            await asyncio.sleep(2)
