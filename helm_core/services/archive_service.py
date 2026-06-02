"""Локальный архив проектов.

Кладёт zip-копии папок проекта в локальный архив, группируя по
"первому слову" имени (регистронезависимо), с авто-версионированием
v1, v2, v3 ... и таймстемпом в имени файла.

Структура:
    <archive_root>/
        <group_name>/
            v1_2026-04-26_0234.zip
            v2_2026-04-27_1120.zip
            ...

Группировка: проекты "helm", "helm-fix bugs", "Helm v0.9" → одна папка
"helm". "автопарк python v2", "автопарк (Python)" → одна папка "автопарк".

Алгоритм первого слова:
    1. lowercase + strip whitespace
    2. разбить по любому из: пробел, табуляция, дефис, подчёркивание
    3. с первого токена снять окружающую пунктуацию (точки, скобки и т.п.)
       но оставить буквы/цифры (включая кириллицу)
    4. использовать как ключ группы
"""
from __future__ import annotations

import os
import re
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from helm_core import settings_store
from helm_core.config import ARCHIVE_DIR as _ARCHIVE_DIR

# Те же исключения что и в share.py - node_modules/.git и т.п. не архивим.
_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env",
    ".next", "dist", "build", ".idea", ".vscode", "target", ".cache",
    ".pytest_cache", ".mypy_cache", ".tox", ".parcel-cache", ".turbo",
}

# Порог "большого проекта" - фронт спрашивает доп. подтверждение.
LARGE_BYTES = 500 * 1024 * 1024  # 500 MB

# ─── Public helpers ─────────────────────────────────────────────────────────


def archive_root() -> Path:
    """Где живёт архив. Берёт из settings.archive_dir, иначе дефолт."""
    raw = str(settings_store.get("archive_dir") or "").strip()
    return Path(raw) if raw else _ARCHIVE_DIR


def first_word_key(name: str) -> str:
    """Нормализованный ключ группировки - первое слово имени проекта."""
    if not name:
        return ""
    s = str(name).strip().lower()
    parts = re.split(r"[\s\-_]+", s)
    for p in parts:
        cleaned = re.sub(r"^[^\w]+|[^\w]+$", "", p, flags=re.UNICODE)
        if cleaned:
            return cleaned
    return ""


def find_group_dir(root: Path, project_name: str) -> Optional[Path]:
    """Найти существующую папку группы для имени проекта (None если нет)."""
    key = first_word_key(project_name)
    if not key or not root.exists():
        return None
    for child in root.iterdir():
        if not child.is_dir():
            continue
        if first_word_key(child.name) == key:
            return child
    return None


def next_version_num(group_dir: Path) -> int:
    """Следующий номер версии в папке (max существующего vN_*.zip + 1)."""
    if not group_dir.exists():
        return 1
    pattern = re.compile(r"^v(\d+)_", re.IGNORECASE)
    max_n = 0
    for f in group_dir.iterdir():
        if not f.is_file() or f.suffix.lower() != ".zip":
            continue
        m = pattern.match(f.name)
        if m:
            try:
                n = int(m.group(1))
                if n > max_n:
                    max_n = n
            except ValueError:
                pass
    return max_n + 1


def estimate_size(src: Path) -> int:
    """Грубая оценка размера папки (без skip-dirs)."""
    if not src.exists():
        return 0
    if src.is_file():
        try:
            return src.stat().st_size
        except OSError:
            return 0
    total = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                continue
    return total


def _check_no_recursion(src: Path, root: Path) -> None:
    """Бросает ValueError если src и root перекрываются."""
    if not root.exists():
        return
    try:
        src_abs = str(src.resolve())
        root_abs = str(root.resolve())
    except OSError:
        return
    sep = os.sep
    if src_abs == root_abs:
        raise ValueError("Нельзя архивировать саму папку архива.")
    if src_abs.startswith(root_abs + sep):
        raise ValueError("Источник находится внутри папки архива - отказ.")
    if root_abs.startswith(src_abs + sep):
        raise ValueError("Папка архива внутри источника - будет рекурсия.")


# ─── Main entrypoint ────────────────────────────────────────────────────────

def archive_project(src_path, project_name, *, archive_dir=None, on_progress=None):
    """Заархивировать src_path как новую версию в архиве.

    Возвращает dict: ok, group_name, group_dir, version, zip_path, size, took_ms
    Бросает ValueError / FileNotFoundError при проблемах.
    """
    src = Path(src_path)
    if not src.exists():
        raise FileNotFoundError(f"Папка проекта не существует: {src_path}")
    if not src.is_dir() and not src.is_file():
        raise ValueError(f"Не файл и не папка: {src_path}")

    root = archive_dir or archive_root()

    # Защита от рекурсии (бросает ValueError)
    _check_no_recursion(src, root)

    root.mkdir(parents=True, exist_ok=True)

    # Найти/создать папку группы.
    existing = find_group_dir(root, project_name)
    if existing is not None:
        group_dir = existing
    else:
        key = first_word_key(project_name) or "untitled"
        group_dir = root / key
        group_dir.mkdir(parents=True, exist_ok=True)

    version = next_version_num(group_dir)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    zip_name = f"v{version}_{stamp}.zip"
    zip_path = group_dir / zip_name

    started = time.time()
    if on_progress:
        try: on_progress(2, f"Считаю размер {src.name}…")
        except Exception: pass

    # Сбор файлов
    files_list = []
    total_bytes = 0
    if src.is_file():
        files_list.append(src)
        try: total_bytes = src.stat().st_size
        except OSError: total_bytes = 0
    else:
        for root_dir, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
            for f in files:
                full = Path(root_dir) / f
                try:
                    total_bytes += full.stat().st_size
                    files_list.append(full)
                except OSError:
                    continue
    total_bytes = max(1, total_bytes)

    written = 0
    if on_progress:
        try: on_progress(5, f"Архивирую {len(files_list)} файлов")
        except Exception: pass

    # Атомарная запись: .tmp → rename. Корень в архиве - src.name (чтобы
    # при распаковке не разваливалось всё в текущую папку).
    tmp_path = zip_path.with_suffix(".zip.tmp")
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
            base = src.parent
            for i, full in enumerate(files_list):
                try:
                    arcname = full.relative_to(base)
                    zf.write(full, arcname)
                    written += full.stat().st_size
                    if on_progress and (i % 25 == 0 or i == len(files_list) - 1):
                        pct = 5 + int(90 * written / total_bytes)
                        try: on_progress(pct, f"Архивирую {i + 1}/{len(files_list)}")
                        except Exception: pass
                except Exception:
                    continue
        tmp_path.replace(zip_path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise

    if on_progress:
        try: on_progress(100, "Готово")
        except Exception: pass

    return {
        "ok": True,
        "group_name": group_dir.name,
        "group_dir": str(group_dir),
        "version": version,
        "zip_path": str(zip_path),
        "zip_name": zip_name,
        "size": zip_path.stat().st_size if zip_path.exists() else 0,
        "files": len(files_list),
        "took_ms": int((time.time() - started) * 1000),
    }
