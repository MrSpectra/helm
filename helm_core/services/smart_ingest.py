"""Smart task decomposition - Batch API (preferred) or Claude CLI (fallback).

For free-form text like "я хочу сделать бота для заказов с корзиной и платежами"
we ask Claude to decompose it into a JSON list of tasks.

Opt-in via ``smart_split=true`` on ``POST /ingest``.

Priority order:
1. **Batch API** - uses the Anthropic key already stored in settings_store;
   50 % cheaper, polls async with asyncio.sleep.
2. **Claude CLI** - headless subprocess fallback when the key is absent or the
   batch request fails.
3. **Regex parser** - ultimate fallback handled by the caller (services/ingest).
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Optional

from helm_core.services.batch_client import BatchClient

# Minimal, structured prompt - JSON out, nothing else.
_PROMPT = """You are a senior engineering lead decomposing a task brief for an autonomous coding agent.

Return ONLY a JSON object - no markdown, no prose. Schema:

{
  "project_name": "short 2-5 word name (optional)",
  "tasks": [
    {
      "title": "imperative verb phrase, ≤80 chars",
      "description": "1-3 sentences: what, why, key constraints",
      "priority": 1,
      "mode": "hybrid",
      "skill_hint": "implement",
      "acceptance": "one sentence: how to verify this is done"
    }
  ]
}

Rules:
- 5-15 tasks, ordered by dependencies (foundation first).
- Each title is a concrete action, not a category.
- skill_hint must be one of: design | implement | debug | verify | refactor
  - design: new architecture, major feature design, API contracts
  - implement: writing new code, adding functionality (default)
  - debug: fixing bugs, investigating failures
  - verify: testing, smoke tests, integration checks
  - refactor: restructuring existing code without changing behaviour
- mode: "pr" for risky changes (migrations, auth, CI), "autopilot" for safe changes, "hybrid" otherwise.
- acceptance: concrete, testable criterion (e.g. "curl /health returns 200").

BRIEF:
---
{TEXT}
---

JSON:"""


def _sanitize_tasks(tasks: list) -> list[dict]:
    """Validate and normalise a raw task list from Claude's JSON output."""
    clean: list[dict] = []
    for t in tasks:
        if not isinstance(t, dict):
            continue
        title = str(t.get("title", "")).strip()
        if not title:
            continue
        desc = str(t.get("description") or t.get("desc") or "").strip()
        try:
            prio = int(t.get("priority") or 3)
        except (TypeError, ValueError):
            prio = 3
        prio = max(1, min(5, prio))
        mode = str(t.get("mode") or "hybrid").strip().lower()
        if mode not in ("hybrid", "autopilot", "pr"):
            mode = "hybrid"
        raw_hint = str(t.get("skill_hint") or "implement").strip().lower()
        if raw_hint not in ("design", "implement", "debug", "verify", "refactor"):
            raw_hint = "implement"
        acceptance = str(t.get("acceptance") or "").strip()[:500]
        clean.append({
            "title": title[:200],
            "desc": desc[:2000],
            "prio": prio,
            "mode": mode,
            "skill_hint": raw_hint,
            "acceptance": acceptance,
        })
    return clean


def _extract_output(log_path: str) -> str:
    """Return everything after the '--- output ---' marker in the claude log."""
    try:
        raw = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    marker = "--- output ---"
    idx = raw.find(marker)
    return raw[idx + len(marker) :].strip() if idx >= 0 else raw.strip()


def _parse_json(raw: str) -> Optional[dict]:
    """Be liberal - find the first {...} JSON blob in the text."""
    if not raw:
        return None
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
    raw = re.sub(r"\s*```\s*$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


# ── Batch API path ────────────────────────────────────────────────────────


async def _decompose_via_batch(text: str, timeout_sec: float) -> Optional[dict]:
    """Submit decomposition as a Batch API request; poll for result.

    Returns the same ``{"project_name": ..., "tasks": [...]}`` dict as the CLI
    path, or *None* if the batch path is unavailable or fails.
    """
    import asyncio
    import uuid

    client = BatchClient()
    if not client.available:
        return None

    request_id = f"ingest-{uuid.uuid4().hex[:12]}"
    prompt = _PROMPT.replace("{TEXT}", text[:8000])

    batch_id = await asyncio.get_event_loop().run_in_executor(
        None,
        lambda: client.create([
            {
                "custom_id": request_id,
                "params": {
                    "model": "claude-haiku-4-5-20251001",
                    "max_tokens": 4096,
                    "messages": [{"role": "user", "content": prompt}],
                },
            }
        ]),
    )
    if batch_id is None:
        return None

    # Poll until done or timeout (short deadline since ingest is user-facing).
    import asyncio as _asyncio

    elapsed = 0.0
    interval = 5.0
    while elapsed < timeout_sec:
        await _asyncio.sleep(interval)
        elapsed += interval

        status, results = await asyncio.get_event_loop().run_in_executor(
            None, lambda b=batch_id: client.poll(b)
        )
        if status == "ended":
            for r in results:
                if r["custom_id"] == request_id:
                    if r["error"] or not r["content"]:
                        return None
                    parsed = _parse_json(r["content"])
                    if not parsed or not isinstance(parsed, dict):
                        return None
                    tasks = _sanitize_tasks(parsed.get("tasks") or [])
                    if not tasks:
                        return None
                    project_name = parsed.get("project_name") or None
                    if project_name:
                        project_name = str(project_name).strip()[:60] or None
                    return {"project_name": project_name, "tasks": tasks}
            return None
        if status == "error":
            return None
        interval = min(interval * 1.5, 30.0)

    return None  # timed out - caller falls back to CLI


# ── CLI path (original) ───────────────────────────────────────────────────


async def _decompose_via_cli(text: str, timeout_sec: float) -> Optional[dict]:
    """Original Claude CLI-based decomposition path."""
    try:
        from helm_core.services import claude_runner
    except Exception:
        return None

    ok, _where = claude_runner.check_available()
    if not ok:
        return None

    prompt = _PROMPT.replace("{TEXT}", text[:8000])
    tmpdir = tempfile.mkdtemp(prefix="helm-smart-ingest-")
    log_path = str(Path(tmpdir) / "claude.log")
    try:
        res = await claude_runner.run(
            prompt=prompt,
            cwd=tmpdir,
            log_path=log_path,
            timeout_sec=timeout_sec,
        )
    except Exception:
        return None
    if res.exit_code != 0 or res.timed_out:
        return None

    raw = _extract_output(log_path)
    parsed = _parse_json(raw)
    if not parsed or not isinstance(parsed, dict):
        return None
    tasks = _sanitize_tasks(parsed.get("tasks") or [])
    if not tasks:
        return None
    project_name = parsed.get("project_name") or None
    if project_name:
        project_name = str(project_name).strip()[:60] or None
    return {"project_name": project_name, "tasks": tasks}


# ── Public API ────────────────────────────────────────────────────────────


async def smart_decompose(text: str, timeout_sec: float = 120.0) -> Optional[dict]:
    """Return ``{"project_name": str|None, "tasks": [...]}`` or None on failure.

    Tries the Anthropic Batch API first (50 % cheaper); falls back to the
    Claude CLI subprocess; returns None if both paths fail - the caller should
    fall back to the regex parser.
    """
    # Batch API path (preferred - no subprocess, 50 % discount).
    result = await _decompose_via_batch(text, timeout_sec=min(timeout_sec, 90.0))
    if result is not None:
        return result

    # CLI fallback.
    return await _decompose_via_cli(text, timeout_sec=timeout_sec)
