"""Free-text → list[{title, desc, prio}] parser.

Pure functions — no DB, no FastAPI. Imported by ``services.ingest``.
Understands:
  * P1..P5 section headers (``## P1: фундамент``) → priority comes from the number
  * bullets ``-``, ``*``, ``•``, ``1.``, ``2.``  — one bullet = one task
  * blank lines as paragraph separators
  * "Критично:/Важно:/Потом:" prefixes override section priority
"""
from __future__ import annotations

import re


def norm_title(s: str) -> str:
    """Normalised key for de-dup: lowercase, no punctuation, collapsed spaces."""
    s = s.lower()
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


_P1 = ("критичн", "срочно", "блокер", "сломан", "не работает", "баг", "fix", "починить", "critical", "urgent")
_P2 = ("важно", "основн", "ядро", "main", "core", "нужно сделать")
_P4 = ("мелоч", "полиров", "красив", "ui", "анимац", "nice to have")
_P5 = ("потом", "может быть", "опциональ", "идея", "в будущем", "когда-нибудь")


def guess_priority(text: str, default: int = 3) -> int:
    t = text.lower()
    if any(k in t for k in _P1):
        return 1
    if any(k in t for k in _P2):
        return 2
    if any(k in t for k in _P5):
        return 5
    if any(k in t for k in _P4):
        return 4
    return default


_SECTION_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?[\[\(]?\s*p\s*([1-5])\b[\s\-–—:.\)\]]*\s*(.*?)(?:\*\*)?\s*$",
    re.IGNORECASE,
)
_BULLET_RE = re.compile(
    r"^\s*(?:[-*•●▪◦]|\d+[.)]|[IVX]+[.)])\s+(.+)$", re.IGNORECASE
)


def split_text_to_tasks(text: str) -> list[dict]:
    """Split arbitrary text into tasks. Returns a list of dicts.

    Each dict: {"title": str, "desc": str, "prio": 1..5}.
    """
    text = (text or "").strip()
    if not text:
        return []
    lines = [ln.rstrip() for ln in text.splitlines()]

    # Step 1: look for 2+ section headers. If found — parse by sections.
    section_idx: list[tuple[int, int]] = []
    for i, ln in enumerate(lines):
        m = _SECTION_RE.match(ln)
        if m and (m.group(2) or "").strip() or (
            m and _BULLET_RE.search(ln) is None and ln.strip()
        ):
            s = ln.strip()
            if re.match(r"^\s*(?:#{1,6}\s*)?[\[\(]?\s*p\s*[1-5]\b", s, re.IGNORECASE):
                section_idx.append((i, int(m.group(1))))

    if len(section_idx) >= 2:
        return _parse_sectioned(lines, section_idx)

    # Step 2: plain bullets without sections
    bullets = [_BULLET_RE.match(ln) for ln in lines]
    if sum(1 for b in bullets if b) >= 2:
        tasks: list[dict] = []
        current_title: str | None = None
        current_extra: list[str] = []
        for ln, m in zip(lines, bullets):
            if m:
                if current_title is not None:
                    tasks.append(_mk_task(current_title, current_extra, default_prio=3))
                current_title = m.group(1).strip()
                current_extra = []
            elif current_title is not None and ln.strip():
                current_extra.append(ln.strip())
            elif not ln.strip() and current_title is not None:
                tasks.append(_mk_task(current_title, current_extra, default_prio=3))
                current_title, current_extra = None, []
        if current_title is not None:
            tasks.append(_mk_task(current_title, current_extra, default_prio=3))
        return [t for t in tasks if t["title"]]

    # Step 3: blank lines as paragraph delimiters
    blocks = re.split(r"\n\s*\n", text)
    blocks = [b.strip().replace("\n", " ") for b in blocks if b.strip()]
    if len(blocks) >= 2:
        return [_mk_task(b, [], 3) for b in blocks]

    # Step 4: long text split by sentence boundaries
    sents = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+(?=[А-ЯA-Z])", text)
        if len(s.strip()) > 15
    ]
    if len(sents) >= 3:
        return [_mk_task(s, [], 3) for s in sents]

    # Otherwise — single task
    return [_mk_task(text, [], 3)]


def _parse_sectioned(lines: list[str], section_idx: list[tuple[int, int]]) -> list[dict]:
    """Section parser: each P<N> section sets default priority N for its bullets."""
    tasks: list[dict] = []
    bounds = section_idx + [(len(lines), None)]
    for k in range(len(section_idx)):
        start = bounds[k][0] + 1
        end = bounds[k + 1][0]
        default_prio = bounds[k][1]
        section_lines = lines[start:end]
        bullets = [_BULLET_RE.match(ln) for ln in section_lines]
        if sum(1 for b in bullets if b) >= 1:
            current_title: str | None = None
            current_extra: list[str] = []
            for ln, m in zip(section_lines, bullets):
                if m:
                    if current_title is not None:
                        tasks.append(_mk_task(current_title, current_extra, default_prio))
                    current_title = m.group(1).strip()
                    current_extra = []
                elif current_title is not None and ln.strip():
                    current_extra.append(ln.strip())
                elif not ln.strip() and current_title is not None:
                    tasks.append(_mk_task(current_title, current_extra, default_prio))
                    current_title, current_extra = None, []
            if current_title is not None:
                tasks.append(_mk_task(current_title, current_extra, default_prio))
        else:
            # no bullets — paragraphs become tasks
            body = "\n".join(section_lines).strip()
            if body:
                for block in re.split(r"\n\s*\n", body):
                    block = block.strip()
                    if block:
                        tasks.append(
                            _mk_task(block.replace("\n", " "), [], default_prio)
                        )
    return [t for t in tasks if t["title"]]


def _mk_task(title_raw: str, extra_lines: list[str], default_prio: int) -> dict:
    """Build a task dict from a raw title + extra lines, honouring keyword prefixes."""
    title_raw = title_raw.strip()
    prio = guess_priority(title_raw, default_prio)
    if prio == default_prio and extra_lines:
        prio = guess_priority(" ".join(extra_lines), default_prio)
    title = make_title(title_raw)
    desc_parts: list[str] = []
    if len(title_raw) > len(title):
        desc_parts.append(title_raw)
    if extra_lines:
        desc_parts.append("\n".join(extra_lines))
    desc = "\n\n".join(desc_parts).strip()
    return {"title": title, "desc": desc, "prio": prio}


def make_title(s: str, limit: int = 80) -> str:
    s = re.sub(r"\s+", " ", s).strip().strip(".")
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def slugify(s: str) -> str:
    s = re.sub(r"\s+", "-", s.strip().lower())
    s = re.sub(r"[^a-zа-я0-9\-_]+", "", s, flags=re.IGNORECASE)
    return s[:50].strip("-_") or "project"


def auto_name_from_text(text: str) -> str:
    """Best-effort project name = first meaningful line, sans bullets/section headers."""
    first_line = ""
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if re.match(r"^\s*(?:#{1,6}\s*)?[\[\(]?\s*p\s*[1-5]\b", s, re.IGNORECASE):
            continue
        first_line = s
        break
    first_line = re.sub(r"^\s*[-*•●▪◦]\s*", "", first_line)
    first_line = re.sub(r"^\s*\d+[.)]\s*", "", first_line)
    first_line = re.sub(r"^#+\s*", "", first_line)
    first_line = re.sub(
        r"^(хочу\s+чтобы\s+ты\s+|хочу\s+|сделай\s+|создай\s+|нужно\s+|давай\s+)",
        "",
        first_line,
        flags=re.IGNORECASE,
    )
    first_line = re.split(r"[.,;]", first_line, 1)[0].strip()
    words = first_line.split()[:6]
    name = " ".join(words).strip() or "Идея"
    return name[:60]
