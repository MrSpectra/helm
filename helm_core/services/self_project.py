"""Детектор «это задача про сам Helm» + auto-get/create Helm self-проекта.

Когда пользователь импортирует текст через /ingest и не указал явно проект —
мы смотрим на содержимое. Если текст явно про правку самого Helm (упоминает
модули типа ``helm_core`` или ``worker_pool``, эндпоинты, таблицы БД, файлы
типа ``web/index.html``) — импорт уходит в специальный self-проект, путь
которого указывает на ``CORE_DIR`` (папка с исходниками Helm). Так задачи
не теряются в пустой папке на C:\\ и Claude реально работает с нужным кодом.

Self-проект по умолчанию создаётся в безопасном режиме:
  * ``parallel_limit=1`` — никаких параллельных правок живого кода.
  * ``run_mode='review'`` с ``review_every=3`` — после каждых 3 задач пауза.
  * ``effort_mode='fixed'`` с ``effort_fixed='high'`` — правки кода Helm
    требуют внимательности, экономить на them не надо.
"""
from __future__ import annotations

import re
import time
from typing import Optional

from helm_core.config import CORE_DIR
from helm_core.db import db


# ── Keyword detectors ─────────────────────────────────────────────────────
# HIGH — даже одно совпадение говорит что задача почти точно про Helm.
_HIGH_SCORE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bhelm_core\b",
        r"\bworker_pool\b",
        r"\bclaude_runner\b",
        r"\bsettings_store\b",
        r"\bproject_refs\b",
        r"\brate_limit_watcher\b",
        r"\bbootstrap_project_folder\b",
        r"/projects\b",
        r"/ingest\b",
        r"/tasks/next\b",
        r"/events\b",
        r"/control/(pause|resume|stop-after-current|restart)",
        r"/pool/(start|stop|restart)",
        r"\bProjectView\b",
        r"\bProjectsList\b",
        r"\bStartPopover\b",
        r"\bIngestModal\b",
        r"\bTrashView\b",
        r"\bbook_plan\b",
        r"\bbook_write\b",
        r"\bbook_char_extract\b",
        r"web/index\.html",
        r"helm_core/",
        r"services/worker_pool",
        r"routes/projects",
        r"routes/ingest",
        r"CREATE\s+TABLE\s+(books|chapters|book_characters|project_refs)",
        r"\b_MIGRATIONS\b",
        r"\bschema_version\b",
        r"\brun_mode\b",
        r"\breview_every\b",
        r"\beffort_mode\b",
        r"\beffort_fixed\b",
        r"\bparallel_limit\b",
        r"\bdeleted_at\b",
    )
)

# MED — два попадания или больше = тоже Helm.
_MED_SCORE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bhelm\b",
        r"сайдбар",
        r"топбар",
        r"\bkanban\b",
        r"воркер[\- ]?пул",
        r"worker\s*pool",
        r"поповер",
        r"\bpopover\b",
        r"\bUI\s+Helm\b",
        r"в\s+Helm",
        r"\bFastAPI\b.*воркер",
        r"миграци[юия]\s+БД",
        r"self-edit|self\s+edit",
    )
)


def looks_like_helm_task(text: str) -> tuple[bool, list[str]]:
    """Определить, относится ли текст к правкам самого Helm.

    Возвращает (is_self, matched_keywords). Правило:
      * Хотя бы одно HIGH-совпадение → True.
      * Два и более MED-совпадений → True.
      * Иначе False.
    """
    if not text:
        return False, []
    matches: list[str] = []
    for pat in _HIGH_SCORE_PATTERNS:
        m = pat.search(text)
        if m:
            matches.append(m.group(0))
    if matches:
        return True, matches

    med_hits: list[str] = []
    for pat in _MED_SCORE_PATTERNS:
        m = pat.search(text)
        if m:
            med_hits.append(m.group(0))
    if len(med_hits) >= 2:
        return True, med_hits
    return False, []


# ── Self-project helpers ──────────────────────────────────────────────────
_SELF_PATH = str(CORE_DIR.resolve())


def get_self_project() -> Optional[dict]:
    """Найти существующий Helm self-проект (по path==CORE_DIR) или None."""
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM projects WHERE path=? AND deleted_at IS NULL "
            "ORDER BY id ASC LIMIT 1",
            (_SELF_PATH,),
        ).fetchone()
    return dict(r) if r else None


def ensure_self_project() -> tuple[int, bool, str]:
    """Получить id self-проекта, создав при необходимости.

    Returns (pid, created, name). ``created=True`` значит что проект был
    создан именно сейчас (ингест должен это залогировать).
    """
    existing = get_self_project()
    if existing:
        return int(existing["id"]), False, str(existing["name"])

    base_name = "Helm (self)"
    name = base_name
    with db() as conn:
        i = 1
        while conn.execute(
            "SELECT 1 FROM projects WHERE name=?", (name,)
        ).fetchone():
            i += 1
            name = f"{base_name} #{i}"
        cur = conn.execute(
            """INSERT INTO projects(
                   name, path, repo_url, vision, created_at,
                   parallel_limit, main_branch,
                   run_mode, review_every, effort_mode, effort_fixed
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                name,
                _SELF_PATH,
                None,
                (
                    "Self-проект: правки самого Helm. Путь указывает на "
                    "исходники работающего сервера. Будь осторожен: "
                    "некорректный код остановит сам Helm."
                ),
                time.time(),
                1,            # parallel_limit: никакой параллельности
                "main",
                "review",     # run_mode: пауза каждые N задач
                3,            # review_every
                "fixed",      # effort_mode: фикс
                "high",       # effort_fixed: правки Helm = HIGH
            ),
        )
        pid = int(cur.lastrowid)
    return pid, True, name


# ── Auto-verify task payload ──────────────────────────────────────────────
_VERIFY_TITLE = "Финалка: проверить всё и синхронизировать"

_VERIFY_DESC = """Это авто-добавленная задача после серии импортированных задач.
Твоя цель — убедиться что проект в рабочем состоянии и ничего не поломано
предыдущими правками.

Чек-лист:

1. **Синтаксис изменённых файлов**
   - Python: `python -m py_compile <файл>` (или импорт через `python -c`)
   - JSON: `python -m json.tool < <файл> > /dev/null`
   - HTML/JS: глазами найди явные ошибки (несбалансированные теги/скобки,
     лишние запятые в JSX)

2. **Если есть verify.py в скиллах (`~/.claude/skills/auto-verify/scripts/verify.py`)**
   — запусти его на папке проекта в режиме `--quick`. Исправь все ✗.

3. **Если проект — часть Helm** (имеет папку `helm_core/`):
   - Импортируй `helm_core.db` и вызови `init_db()` — миграции должны пройти
   - Проверь что новые маршруты зарегистрированы в `app.py`
   - Проверь что новые колонки/таблицы есть через `PRAGMA table_info` или
     `SELECT name FROM sqlite_master`
   - Убедись что нумерация миграций без пропусков

4. **Если есть папка-близнец** (например `Desktop/Helm/core` и
   `Desktop/Авто работа с Клодом/core`) — синхронизируй изменённые файлы
   между ними. Приоритет — та, где сделаны правки в этой сессии.

5. **Короткий отчёт в конце**:
   - Что проверено ✓
   - Что исправлено в процессе
   - Что НЕ удалось автоматически — человеку на заметку
   - Нужен ли рестарт сервера для подхвата правок (обычно да, если менялся
     Python-код)

Если что-то не получается автоматически — не падай и не ломай существующее.
Просто опиши это в логе. Лучше сделать 80% и честно сказать про оставшиеся
20%, чем пытаться до упора и сломать уже сделанное."""


def build_verify_task(priority: int = 2, mode: str = "hybrid") -> dict:
    """Вернуть dict-описание авто-финальной задачи для вставки в БД.

    Формат совпадает с тем что использует ``_insert_tasks_sync`` в ingest.
    """
    return {
        "title": _VERIFY_TITLE,
        "desc": _VERIFY_DESC,
        "prio": priority,
        "mode": mode,
    }


def is_verify_task_title(title: str) -> bool:
    """Проверить, не это ли уже финалка (чтобы не дублировать при повторном ингесте)."""
    return (title or "").strip().startswith("Финалка:")
