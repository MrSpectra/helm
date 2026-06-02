"""Read project file tree + key file contents for embedding in Messages API prompts.

Used by the Batch API path of auto_improve so that Claude can analyse the
project without agentic tool access (ls / cat) - context is pre-read and
injected directly into the message body.
"""
from __future__ import annotations

from pathlib import Path

_IMPORTANT_FILES = [
    "README.md",
    "README.rst",
    "README.txt",
    "CLAUDE.md",
    "AGENTS.md",
    "pyproject.toml",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "requirements.txt",
    "requirements-dev.txt",
    "Makefile",
    "docker-compose.yml",
    "docker-compose.yaml",
    ".env.example",
]
_CODE_EXTS = {".py", ".js", ".ts", ".go", ".rs", ".java", ".rb", ".php", ".swift", ".kt"}
_SKIP_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "env",
    ".mypy_cache",
    "dist",
    "build",
    ".next",
    "coverage",
    "_helm",
    ".pytest_cache",
    ".ruff_cache",
    "htmlcov",
}
_MAX_FILE_CHARS = 3_000
_MAX_TREE_LINES = 200
_MAX_TOTAL_CHARS = 40_000


def _walk_tree(root: Path, max_depth: int, prefix: str = "") -> list[str]:
    """Recursive directory listing capped at *max_depth*."""
    lines: list[str] = []
    try:
        entries = sorted(root.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except PermissionError:
        return lines
    for entry in entries:
        if entry.name.startswith(".") and entry.name not in {".env.example", ".github"}:
            continue
        if entry.name in _SKIP_DIRS:
            continue
        if entry.is_dir():
            lines.append(f"{prefix}{entry.name}/")
            if max_depth > 1:
                lines.extend(_walk_tree(entry, max_depth - 1, prefix + "  "))
        else:
            lines.append(f"{prefix}{entry.name}")
    return lines


def read_project_context(project_path: str, max_total_chars: int = _MAX_TOTAL_CHARS) -> str:
    """Build a text snapshot of the project for inclusion in a Messages API prompt.

    Returns a multi-section Markdown string containing the directory tree and
    the contents of important files. Respects *max_total_chars* to stay within
    token budgets.
    """
    root = Path(project_path)
    sections: list[str] = []
    used = 0

    # 1. Directory tree
    tree_lines = _walk_tree(root, max_depth=4)[:_MAX_TREE_LINES]
    tree_text = "\n".join(tree_lines)
    section = f"## Directory structure\n```\n{tree_text}\n```"
    sections.append(section)
    used += len(section)

    # 2. Pinned important files (README, config, etc.)
    for fname in _IMPORTANT_FILES:
        if used >= max_total_chars:
            break
        fpath = root / fname
        if not fpath.is_file():
            continue
        try:
            content = fpath.read_text(encoding="utf-8", errors="replace")[:_MAX_FILE_CHARS]
        except OSError:
            continue
        ext = fpath.suffix.lstrip(".") or "text"
        section = f"## {fname}\n```{ext}\n{content}\n```"
        remaining = max_total_chars - used
        if len(section) > remaining:
            if remaining > 600:
                content = content[: remaining - 100]
                section = f"## {fname}\n```{ext}\n{content}…(truncated)\n```"
            else:
                break
        sections.append(section)
        used += len(section)

    # 3. Top-level code files (entry points, main modules)
    try:
        top_level = sorted(root.iterdir())
    except OSError:
        top_level = []
    for fpath in top_level:
        if used >= max_total_chars:
            break
        if not fpath.is_file() or fpath.suffix not in _CODE_EXTS:
            continue
        if fpath.name.startswith("_") or fpath.name in {"setup.py", "conftest.py"}:
            continue
        try:
            content = fpath.read_text(encoding="utf-8", errors="replace")[:_MAX_FILE_CHARS]
        except OSError:
            continue
        ext = fpath.suffix.lstrip(".")
        section = f"## {fpath.name}\n```{ext}\n{content}\n```"
        if used + len(section) > max_total_chars:
            break
        sections.append(section)
        used += len(section)

    return "\n\n".join(sections)
