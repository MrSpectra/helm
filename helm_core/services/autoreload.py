"""autoreload - фоновый watcher dev-режима: правка helm_core/*.py -> авто хард-рестарт.

Стартует из app.py lifespan как bg-task. Гейтится настройкой ``dev_autoreload``
(по умолчанию ВКЛ, тумблер в HUD). При изменении .py в пакете helm_core зовёт
``trigger_restart()`` из routes.restart - тот же механизм, что и кнопка /restart.

Защита от вечного рестарт-лупа:
  - PythonFilter следит только за .py (игнорит __pycache__/.pyc/.git) - .pyc не триггерит;
  - КРОСС-процессный loop-breaker: timestamps рестартов пишутся в файл и читаются при
    старте КАЖДОГО процесса. Если >MAX_RESTARTS за RESTART_WINDOW сек - авто-рестарт
    само-отключается (dev_autoreload=False), Helm остаётся жив. Счётчик в памяти не
    помог бы: после рестарта процесс новый и счётчик обнулялся бы.
"""
from __future__ import annotations

import json
import os
import time
from collections import deque
from pathlib import Path

from watchfiles import awatch
from watchfiles.filters import PythonFilter

from helm_core import settings_store

PKG_DIR = Path(__file__).resolve().parent.parent  # .../helm_core
MAX_RESTARTS = 6
RESTART_WINDOW = 30.0

_STATE_DIR = Path.home() / ".helm"
_RESTART_LOG = _STATE_DIR / "autoreload-restarts.json"


def _loop_detected_on_start() -> bool:
    """Пишет ts старта текущего процесса, чистит старые, проверяет частоту.

    True -> слишком много стартов за окно (вероятный вечный луп) -> отключаемся.
    """
    now = time.time()
    try:
        ts = json.loads(_RESTART_LOG.read_text(encoding="utf-8")) if _RESTART_LOG.exists() else []
    except Exception:
        ts = []
    ts = [t for t in ts if isinstance(t, (int, float)) and now - t < RESTART_WINDOW]
    ts.append(now)
    try:
        _STATE_DIR.mkdir(parents=True, exist_ok=True)
        _RESTART_LOG.write_text(json.dumps(ts), encoding="utf-8")
    except Exception:
        pass
    return len(ts) > MAX_RESTARTS


async def autoreload_watcher() -> None:
    if _loop_detected_on_start():
        print(
            f"[autoreload] LOOP-BREAKER: >{MAX_RESTARTS} стартов за {RESTART_WINDOW:.0f}s - "
            f"авто-рестарт ОТКЛЮЧЁН. Включи тумбль dev_autoreload в HUD когда разберёшься."
        )
        try:
            settings_store.set("dev_autoreload", False)
        except Exception:
            pass
        return

    # watch крутим всегда (дёшево); сам рестарт гейтим динамически по настройке,
    # чтобы тумблер в HUD работал без перезапуска сервера.
    try:
        async for changes in awatch(PKG_DIR, watch_filter=PythonFilter()):
            if not bool(settings_store.get("dev_autoreload")):
                continue
            files = ", ".join(sorted({Path(p).name for _, p in changes})) or "?"
            print(f"[autoreload] изменился код ({files}) -> хард рестарт")
            try:
                from helm_core.routes.restart import trigger_restart
                trigger_restart(reason=f"autoreload: {files}", notify=False)
            except Exception as e:  # noqa: BLE001
                print(f"[autoreload] trigger_restart failed: {e}")
                continue
            time.sleep(0.3)  # дать detached-хелперу стартовать
            os._exit(0)      # выходим - хелпер через ~4с поднимет свежий процесс
    except Exception as e:  # noqa: BLE001
        print(f"[autoreload] watcher остановлен: {e}")
