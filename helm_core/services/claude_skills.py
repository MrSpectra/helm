"""Чтение скиллов Claude Code из ~/.claude/skills для вкладки Claude Hub.

Список скиллов (name + description из YAML-frontmatter SKILL.md) и полный
просмотр одного SKILL.md. Без FastAPI-зависимостей.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

_FM = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def default_skills_dir() -> Path:
    """Где Claude Code хранит пользовательские скиллы (учитывает CLAUDE_HOME)."""
    env = os.environ.get("CLAUDE_HOME")
    base = Path(env) if env else (Path.home() / ".claude")
    return base / "skills"


def _parse_frontmatter(text: str) -> dict:
    """Минимальный парс YAML-frontmatter: верхнеуровневые `key: value` строки."""
    m = _FM.match(text)
    fm: dict = {}
    if not m:
        return fm
    for line in m.group(1).splitlines():
        if line[:1] in (" ", "\t") or ":" not in line:
            continue  # вложенные/многострочные значения пропускаем
        key, _, val = line.partition(":")
        val = val.strip().strip('"\'')
        if val in (">", "|", ">-", "|-", ">+", "|+"):
            val = ""  # YAML block scalar: содержимое на следующих строках, пропускаем
        fm[key.strip()] = val
    return fm


def list_skills(skills_dir: Optional[Path] = None) -> list[dict]:
    """Список скиллов: {name, dir, description}. Сортировка по имени."""
    sdir = skills_dir or default_skills_dir()
    if not sdir.exists():
        return []
    out: list[dict] = []
    for skill_md in sdir.glob("*/SKILL.md"):
        try:
            text = skill_md.read_text("utf-8", errors="replace")
        except OSError:
            continue
        fm = _parse_frontmatter(text)
        out.append({
            "name": fm.get("name") or skill_md.parent.name,
            "dir": skill_md.parent.name,
            "description": (fm.get("description") or "")[:300],
        })
    out.sort(key=lambda s: s["name"].lower())
    return out


def read_skill(name: str, skills_dir: Optional[Path] = None) -> Optional[dict]:
    """Полный SKILL.md по имени папки или frontmatter-name. None если не найден."""
    sdir = skills_dir or default_skills_dir()
    if not sdir.exists():
        return None

    cand = sdir / name / "SKILL.md"
    if not cand.exists():
        cand = None
        for skill_md in sdir.glob("*/SKILL.md"):
            try:
                fm = _parse_frontmatter(skill_md.read_text("utf-8", errors="replace"))
            except OSError:
                continue
            if fm.get("name") == name or skill_md.parent.name == name:
                cand = skill_md
                break
        if cand is None:
            return None

    try:
        text = cand.read_text("utf-8", errors="replace")
    except OSError:
        return None
    fm = _parse_frontmatter(text)
    return {
        "name": fm.get("name") or cand.parent.name,
        "dir": cand.parent.name,
        "description": fm.get("description", ""),
        "content": text,
    }
