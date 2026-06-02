"""Headless Claude CLI runner.

We use a Claude Code subscription (not the API), which means every task runs:
    claude --print --dangerously-skip-permissions --output-format stream-json "<prompt>"

stdout events (NDJSON) are parsed: text content is written to ``log_path`` in
readable form; the final ``{"type":"result"}`` line is used to capture real
token usage (input/output/cached) and cost_usd which is stored in token_usage.

On every run we also scan the last few KB of output for Claude's rate-limit
messages and record a hit into ``rate_limit_state`` if detected.
"""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import signal
import sys
from pathlib import Path
from typing import Optional

# ── Config (env-overridable) ──────────────────────────────────────────────
CLAUDE_BINARY = os.environ.get(
    "HELM_CLAUDE", os.environ.get("HELM_P_CLAUDE", "claude")
)
CLAUDE_FLAGS = os.environ.get(
    "HELM_CLAUDE_FLAGS",
    os.environ.get(
        "HELM_P_CLAUDE_FLAGS",
        "--print --dangerously-skip-permissions --output-format stream-json --verbose",
    ),
).split()


# Registry: task_id → running subprocess (for cancellation)
_PROC_REGISTRY: dict[int, "asyncio.subprocess.Process"] = {}


class ClaudeResult:
    __slots__ = (
        "exit_code",
        "log_path",
        "timed_out",
        "stderr_tail",
        "rate_limited",
        "rate_limit_reset_at",
        "rate_limit_reason",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "cost_usd",
        "plan_reset_at",    # resetsAt from rate_limit_event (5h window)
        "plan_is_overage",  # True if using overage allowance
    )

    def __init__(
        self,
        exit_code: int,
        log_path: str,
        timed_out: bool,
        stderr_tail: str,
        rate_limited: bool = False,
        rate_limit_reset_at: Optional[float] = None,
        rate_limit_reason: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_tokens: int = 0,
        cost_usd: float = 0.0,
        plan_reset_at: Optional[float] = None,
        plan_is_overage: bool = False,
    ) -> None:
        self.exit_code = exit_code
        self.log_path = log_path
        self.timed_out = timed_out
        self.stderr_tail = stderr_tail
        self.rate_limited = rate_limited
        self.rate_limit_reset_at = rate_limit_reset_at
        self.rate_limit_reason = rate_limit_reason
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cached_tokens = cached_tokens
        self.cost_usd = cost_usd
        self.plan_reset_at = plan_reset_at
        self.plan_is_overage = plan_is_overage


async def run(
    prompt: str,
    cwd: str,
    log_path: str,
    timeout_sec: float,
    task_id: Optional[int] = None,
) -> ClaudeResult:
    """Run claude with ``prompt`` in ``cwd``, teeing output into ``log_path``."""
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)

    cmd = [CLAUDE_BINARY, *CLAUDE_FLAGS, prompt]
    header = (
        "=== helm: claude run ===\n"
        f"cmd: {' '.join(shlex.quote(c) for c in cmd[:-1])} <prompt>\n"
        f"cwd: {cwd}\n"
        f"timeout: {timeout_sec}s\n"
        f"--- prompt ---\n{prompt}\n--- output ---\n"
    )
    with open(log_path, "w", encoding="utf-8") as log:
        log.write(header)
        log.flush()

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            creationflags=(
                # CREATE_NEW_PROCESS_GROUP (0x200) | CREATE_NO_WINDOW (0x08000000)
                # — чистый terminate + скрытый cmd-флешбек у claude.
                (0x00000200 | 0x08000000) if sys.platform == "win32" else 0
            ),
        )
    except FileNotFoundError:
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(
                f"[helm] ERROR: claude CLI не найден ('{CLAUDE_BINARY}'). "
                "Установи Claude Code или выстави HELM_CLAUDE.\n"
            )
        return ClaudeResult(
            exit_code=127,
            log_path=log_path,
            timed_out=False,
            stderr_tail="claude CLI not found",
        )

    if task_id is not None:
        _PROC_REGISTRY[task_id] = proc

    timed_out = False
    usage: dict = {}
    try:
        await asyncio.wait_for(_pump(proc, log_path, usage), timeout=timeout_sec)
    except asyncio.TimeoutError:
        timed_out = True
        await _terminate(proc)
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(f"\n[helm] TIMEOUT после {timeout_sec}s, процесс убит.\n")
    finally:
        if task_id is not None:
            _PROC_REGISTRY.pop(task_id, None)

    exit_code = proc.returncode if proc.returncode is not None else -1
    stderr_tail = _tail(log_path, 4000)

    # Rate-limit detection + bookkeeping.
    rate_limited = False
    reset_at: Optional[float] = None
    rl_reason = ""
    try:
        from helm_core import rate_limit as _rl

        detected = _rl.detect(stderr_tail)
        if detected is not None:
            rate_limited = True
            reset_at = detected.get("reset_at")
            rl_reason = detected.get("reason", "rate_limit")
            try:
                _rl.record_hit(
                    reset_at=reset_at,
                    reason=rl_reason,
                    source="claude",
                    raw=detected.get("raw", "")[:2000],
                )
            except Exception as e:  # noqa: BLE001
                with open(log_path, "a", encoding="utf-8") as log:
                    log.write(f"\n[helm] rate_limit.record_hit failed: {e}\n")
        elif exit_code == 0:
            # A clean successful run implies the limit has lifted.
            try:
                _rl.clear_if_active("claude success")
            except Exception:
                pass
    except Exception as e:  # noqa: BLE001
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(f"\n[helm] rate_limit detection skipped: {e}\n")

    # Persist plan_reset_at so the usage endpoint knows the window boundary.
    if usage.get("plan_reset_at"):
        try:
            from helm_core import settings_store as _ss
            _ss.set("plan_reset_at", str(usage["plan_reset_at"]))
            _ss.set("plan_is_overage", "1" if usage.get("plan_is_overage") else "0")
            if usage.get("overage_reset_at"):
                _ss.set("overage_reset_at", str(usage["overage_reset_at"]))
        except Exception:
            pass

    return ClaudeResult(
        exit_code=exit_code,
        log_path=log_path,
        timed_out=timed_out,
        stderr_tail=stderr_tail,
        rate_limited=rate_limited,
        rate_limit_reset_at=reset_at,
        rate_limit_reason=rl_reason,
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
        cached_tokens=usage.get("cached_tokens", 0),
        cost_usd=usage.get("cost_usd", 0.0),
        plan_reset_at=usage.get("plan_reset_at"),
        plan_is_overage=bool(usage.get("plan_is_overage", False)),
    )


async def _pump(
    proc: asyncio.subprocess.Process, log_path: str, usage: dict
) -> None:
    """Read stdout line-by-line.

    If Claude is running in --output-format stream-json mode, each line is a
    JSON event. We extract readable text and capture the final usage stats.
    If Claude is running in plain-text mode (custom HELM_CLAUDE_FLAGS without
    --output-format), lines are written as-is.
    """
    assert proc.stdout is not None
    buf = b""
    with open(log_path, "ab") as log:
        while True:
            chunk = await proc.stdout.read(4096)
            if not chunk:
                # Flush any remaining buffered data
                if buf:
                    _process_line(buf.decode("utf-8", errors="replace"), log, usage)
                break
            buf += chunk
            while b"\n" in buf:
                raw_line, buf = buf.split(b"\n", 1)
                line = raw_line.decode("utf-8", errors="replace")
                _process_line(line, log, usage)
    await proc.wait()


def _process_line(line: str, log_file, usage: dict) -> None:
    """Parse one output line. Handles both stream-json events and plain text."""
    stripped = line.strip()
    if not stripped:
        return
    # Try to parse as JSON event (stream-json mode)
    if stripped.startswith("{"):
        try:
            obj = json.loads(stripped)
        except (json.JSONDecodeError, ValueError):
            obj = None
        if obj is not None:
            t = obj.get("type", "")
            if t == "assistant":
                # Extract text blocks from the message
                for block in obj.get("message", {}).get("content", []):
                    if isinstance(block, dict) and block.get("type") == "text":
                        text = block.get("text", "")
                        if text:
                            log_file.write((text + "\n").encode("utf-8", errors="replace"))
                            log_file.flush()
            elif t == "tool_use":
                name = obj.get("name", "?")
                inp = obj.get("input", {})
                try:
                    inp_str = json.dumps(inp, ensure_ascii=False)[:300]
                except Exception:
                    inp_str = str(inp)[:300]
                log_file.write(f"[Tool: {name}] {inp_str}\n".encode("utf-8", errors="replace"))
                log_file.flush()
            elif t == "result":
                u = obj.get("usage", {})
                usage["input_tokens"] = int(u.get("input_tokens", 0))
                usage["output_tokens"] = int(u.get("output_tokens", 0))
                usage["cached_tokens"] = int(u.get("cache_read_input_tokens", 0))
                # Claude CLI uses "total_cost_usd" in result, fallback to "cost_usd"
                cost = float(
                    obj.get("total_cost_usd") or obj.get("cost_usd") or 0.0
                )
                usage["cost_usd"] = cost
                summary = (
                    f"\n[helm] tokens: in={usage['input_tokens']} "
                    f"out={usage['output_tokens']} "
                    f"cached={usage['cached_tokens']} "
                    f"cost=${cost:.4f}\n"
                )
                log_file.write(summary.encode("utf-8"))
                log_file.flush()
            elif t == "rate_limit_event":
                # Real plan usage window from the Anthropic API.
                # rate_limit_info.resetsAt is epoch seconds (int) — the exact
                # moment the 5-hour rolling window resets for this account.
                info = obj.get("rate_limit_info", {})
                resets_at = info.get("resetsAt")
                if resets_at:
                    usage["plan_reset_at"] = float(resets_at)
                overage_resets_at = info.get("overageResetsAt")
                if overage_resets_at:
                    usage["overage_reset_at"] = float(overage_resets_at)
                status = info.get("status", "allowed")
                overage = info.get("overageStatus", "allowed")
                usage["plan_is_overage"] = info.get("isUsingOverage", False)
                # If both primary and overage are not "allowed" → hard rate limit
                if status != "allowed" and overage != "allowed":
                    usage["plan_rate_limited"] = True
            # system/tool_result/user/debug events — skip for log cleanliness
            return
    # Plain text (non-JSON) — write as-is
    log_file.write((stripped + "\n").encode("utf-8", errors="replace"))
    log_file.flush()


async def _terminate(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    try:
        if sys.platform == "win32":
            proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
        else:
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5.0)
            return
        except asyncio.TimeoutError:
            pass
    except Exception:
        pass
    try:
        proc.kill()
        await proc.wait()
    except Exception:
        pass


def _tail(path: str, n_bytes: int) -> str:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > n_bytes:
                f.seek(size - n_bytes)
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def check_available() -> tuple[bool, str]:
    """Fast PATH check."""
    import shutil as _sh

    found = _sh.which(CLAUDE_BINARY)
    if not found:
        return False, f"claude CLI не найден в PATH (пробовали '{CLAUDE_BINARY}')"
    return True, found
