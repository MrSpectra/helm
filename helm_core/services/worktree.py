"""Git worktree wrapper — per-task isolated copies of the repo.

Each parallel task works in its own worktree at
``~/.helm/worktrees/task-<id>/`` on branch ``helm/task-<id>``. On success
the branch merges back into the project's ``main_branch``; on conflict the
merge is aborted and the task is marked failed (the worktree is kept so the
user can resolve manually).

For non-git projects the pool falls back to sequential execution in the
project root (no worktrees).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

# Keep worktrees under ~/.helm so they survive across sessions but are
# isolated from each project's source tree.
WORKTREES_DIR = Path(
    os.environ.get("HELM_WORKTREES", Path.home() / ".helm" / "worktrees")
)
WORKTREES_DIR.mkdir(parents=True, exist_ok=True)


class WorktreeError(RuntimeError):
    """Raised when git worktree operations fail."""


def _git(repo_path: str, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git", "-C", repo_path, *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise WorktreeError(
            f"git {' '.join(args)} failed (code={result.returncode}): "
            f"{result.stderr.strip()}"
        )
    return result


def is_git_repo(path: str) -> bool:
    p = Path(path)
    if not p.is_dir():
        return False
    if (p / ".git").exists():
        return True
    # Maybe it's a worktree — ask git.
    r = _git(str(p), "rev-parse", "--is-inside-work-tree", check=False)
    return r.returncode == 0 and r.stdout.strip() == "true"


def detect_main_branch(repo_path: str, fallback: str = "main") -> str:
    """Return the branch currently checked out at HEAD, or fallback."""
    r = _git(repo_path, "rev-parse", "--abbrev-ref", "HEAD", check=False)
    if r.returncode == 0 and r.stdout.strip() and r.stdout.strip() != "HEAD":
        return r.stdout.strip()
    return fallback


def create(repo_path: str, task_id: int, base_branch: str = "main") -> tuple[str, str]:
    """Create a worktree and return (worktree_path, branch_name)."""
    branch = f"helm/task-{task_id}"
    worktree_dir = WORKTREES_DIR / f"task-{task_id}"

    # Clean up anything left over from a previous attempt.
    if worktree_dir.exists():
        remove(repo_path, str(worktree_dir), branch, ignore_errors=True)

    # Make sure the target branch doesn't already exist.
    check = _git(repo_path, "branch", "--list", branch, check=False)
    if check.stdout.strip():
        _git(repo_path, "branch", "-D", branch, check=False)

    _git(repo_path, "worktree", "add", str(worktree_dir), "-b", branch, base_branch)
    return str(worktree_dir), branch


def merge_back(
    repo_path: str, branch: str, main_branch: str = "main"
) -> tuple[bool, Optional[str]]:
    """Merge ``branch`` into ``main_branch``. Returns (ok, error_msg_or_None)."""
    _git(repo_path, "checkout", main_branch)
    merge = _git(
        repo_path,
        "merge",
        "--no-ff",
        "-m",
        f"Merge {branch}",
        branch,
        check=False,
    )
    if merge.returncode == 0:
        return True, None
    # Conflict — abort.
    _git(repo_path, "merge", "--abort", check=False)
    return False, (merge.stderr or merge.stdout or "conflict").strip()


def remove(
    repo_path: str, worktree_path: str, branch: str, ignore_errors: bool = False
) -> None:
    """Remove a worktree and its branch."""
    try:
        _git(repo_path, "worktree", "remove", "--force", worktree_path, check=False)
    except Exception:
        if not ignore_errors:
            raise
    p = Path(worktree_path)
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)
    _git(repo_path, "branch", "-D", branch, check=False)


def verify_repo(repo_path: str) -> dict:
    """Check that ``repo_path`` is a valid git repo and return a short status."""
    p = Path(repo_path)
    if not p.is_dir():
        raise WorktreeError(f"path does not exist: {repo_path}")
    if not (p / ".git").exists():
        raise WorktreeError(f"not a git repo: {repo_path}")
    branch = _git(repo_path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    status = _git(repo_path, "status", "--porcelain").stdout.strip()
    return {
        "branch": branch,
        "dirty": bool(status),
        "dirty_files": len(status.splitlines()) if status else 0,
    }


def commit_all(worktree_path: str, message: str) -> bool:
    """Stage and commit everything in the worktree. Returns True if a commit was made."""
    check = _git(worktree_path, "status", "--porcelain", check=False)
    if not check.stdout.strip():
        return False
    _git(worktree_path, "add", "-A", check=False)
    c = _git(worktree_path, "commit", "-m", message, check=False)
    return c.returncode == 0
