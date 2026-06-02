"""FastAPI app factory + lifespan + middleware + static mount."""
from __future__ import annotations

import asyncio
import re
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from helm_core import settings_store
from helm_core.config import HELM_PORT, HELM_TOKEN, HELM_VERSION, WEB_DIR
from helm_core.db import init_db
from helm_core.routes import register_routes
from helm_core.services.backup import backup_loop
from helm_core.services.inbox import inbox_watcher
from helm_core.services.rate_limit_watcher import rate_limit_watcher
from helm_core.services.claude_limit_scheduler import claude_limit_scheduler
from helm_core.services.retention import activity_retention_loop
from helm_core.services.timeout import timeout_watcher
from helm_core.services.worker_pool import POOL
from helm_core.services.batch_watcher import batch_watcher
from helm_core.services.tg_review_poller import review_chat_poller


BUILD_TS: int = int(time.time())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seeded = settings_store.seed_from_env()
    if seeded:
        print(f"[settings] seeded from ENV: {', '.join(seeded)}")
    _bg_tasks: list[asyncio.Task] = []
    _bg_tasks.append(asyncio.create_task(inbox_watcher()))
    _bg_tasks.append(asyncio.create_task(backup_loop()))
    _bg_tasks.append(asyncio.create_task(timeout_watcher()))
    _bg_tasks.append(asyncio.create_task(activity_retention_loop()))
    _bg_tasks.append(asyncio.create_task(rate_limit_watcher()))
    _bg_tasks.append(asyncio.create_task(claude_limit_scheduler()))
    _bg_tasks.append(asyncio.create_task(review_chat_poller()))
    _bg_tasks.append(asyncio.create_task(batch_watcher()))
    # Dev-only file watchers depend on the optional `watchfiles` package. If it
    # is not installed, hot-reload is simply disabled - the server still runs.
    try:
        from helm_core.services.file_watcher import file_watcher
        from helm_core.services.autoreload import autoreload_watcher
        _bg_tasks.append(asyncio.create_task(file_watcher()))
        _bg_tasks.append(asyncio.create_task(autoreload_watcher()))
    except Exception as e:  # noqa: BLE001
        print(f"[dev] file watchers disabled (optional dep missing): {e}")

    # Embedded parallel executor - runs tasks inside this process.
    try:
        await POOL.start()
        print(f"[pool] embedded worker pool started ({POOL.size()} slots)")
    except Exception as e:  # noqa: BLE001
        print(f"[pool] start failed: {e}")

    try:
        yield
    finally:
        for t in _bg_tasks:
            t.cancel()
        try:
            await POOL.stop()
        except Exception as e:  # noqa: BLE001
            print(f"[pool] stop failed: {e}")


app = FastAPI(title="helm-core", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:7777", "http://127.0.0.1:7777"],
    allow_origin_regex=r"chrome-extension://.*",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _auth_middleware(request: Request, call_next):
    if HELM_TOKEN and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("X-Helm-Token", "") != HELM_TOKEN:
            return JSONResponse(
                {"detail": "Unauthorized: missing or invalid X-Helm-Token"},
                status_code=401,
            )
    return await call_next(request)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def _index_html():
    """Serve index.html with cache-busted versions for all local scripts."""
    html_path = WEB_DIR / "index.html"
    if not html_path.exists():
        return HTMLResponse("<h1>web/index.html not found</h1>", status_code=404)
    content = html_path.read_text(encoding="utf-8")
    content = re.sub(
        r'(src="src/[^"]+?)(?:\?v=[^"]*)?(")',
        lambda m: f'{m.group(1)}?v={BUILD_TS}{m.group(2)}',
        content,
    )
    return HTMLResponse(
        content=content,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


@app.get("/build-info", include_in_schema=False)
async def _build_info():
    import datetime
    return {
        "ts": BUILD_TS,
        "time": datetime.datetime.fromtimestamp(BUILD_TS).strftime("%H:%M"),
        "version": HELM_VERSION,
    }


# Wire all routers
register_routes(app)

# Mount the dashboard last so /api/* takes precedence
if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
