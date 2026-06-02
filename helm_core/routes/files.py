"""/projects/{pid}/files + /projects/{pid}/file — browse and read project files."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException

from helm_core.db import db

router = APIRouter(tags=["files"])

_TEXT_EXTS = {
    ".md", ".txt", ".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".scss",
    ".json", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".env", ".sh", ".bat",
    ".ps1", ".sql", ".php", ".rb", ".go", ".rs", ".java", ".kt", ".swift",
    ".c", ".h", ".cpp", ".hpp", ".xml", ".svg", ".log",
    ".gitignore", ".gitattributes", ".editorconfig", ".dockerfile",
}
_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env",
    ".next", "dist", "build", ".idea", ".vscode", "target", ".cache",
}
_MAX_FILE_BYTES = 1_000_000  # 1 MB read cap
_MAX_TREE_ENTRIES = 2000


def _safe_resolve(root: Path, rel: str) -> Path:
    """Guard against '../' — the resolved path must stay inside ``root``."""
    p = (root / rel).resolve() if rel else root.resolve()
    root_r = root.resolve()
    try:
        p.relative_to(root_r)
    except ValueError:
        raise HTTPException(400, "path escapes project root")
    return p


@router.get("/projects/{pid}/files")
def list_project_files(pid: int) -> dict:
    with db() as conn:
        r = conn.execute(
            "SELECT path, name FROM projects WHERE id=?", (pid,)
        ).fetchone()
    if not r:
        raise HTTPException(404, "project not found")
    root = Path(r["path"])
    if not root.exists() or not root.is_dir():
        return {"root": str(root), "exists": False, "files": []}
    files: list[dict] = []
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")
        ]
        for fn in filenames:
            if count >= _MAX_TREE_ENTRIES:
                break
            full = Path(dirpath) / fn
            try:
                st = full.stat()
                rel = str(full.relative_to(root)).replace("\\", "/")
                ext = full.suffix.lower()
                files.append(
                    {
                        "path": rel,
                        "size": st.st_size,
                        "mtime": st.st_mtime,
                        "ext": ext,
                        "readable": (
                            ext in _TEXT_EXTS
                            or full.name.lower()
                            in {"dockerfile", "makefile", "readme", "license"}
                        ),
                    }
                )
                count += 1
            except Exception:
                pass
        if count >= _MAX_TREE_ENTRIES:
            break
    files.sort(key=lambda f: f["path"].lower())
    return {
        "root": str(root),
        "exists": True,
        "files": files,
        "truncated": count >= _MAX_TREE_ENTRIES,
    }


@router.get("/projects/{pid}/file")
def read_project_file(pid: int, path: str) -> dict:
    with db() as conn:
        r = conn.execute("SELECT path FROM projects WHERE id=?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "project not found")
    root = Path(r["path"])
    full = _safe_resolve(root, path)
    if not full.exists() or not full.is_file():
        raise HTTPException(404, "file not found")
    size = full.stat().st_size
    if size > _MAX_FILE_BYTES:
        raise HTTPException(
            413, f"file too large ({size} bytes, max {_MAX_FILE_BYTES})"
        )
    ext = full.suffix.lower()
    name = full.name.lower()
    is_text = ext in _TEXT_EXTS or name in {
        "dockerfile",
        "makefile",
        "readme",
        "license",
    }
    if not is_text:
        raise HTTPException(
            415, f"binary file ({ext}) — preview не поддерживается"
        )
    try:
        content = full.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        content = full.read_text(encoding="utf-8", errors="replace")
    return {
        "path": path,
        "size": size,
        "mtime": full.stat().st_mtime,
        "ext": ext,
        "content": content,
    }
