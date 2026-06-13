from __future__ import annotations

import os
import shutil
import subprocess
import sys


def real_git() -> str:
    for candidate in ("/usr/bin/git", "/usr/local/bin/git"):
        if os.path.exists(candidate) and os.access(candidate, os.X_OK):
            return candidate

    found = shutil.which("git")
    if found:
        return found

    print("g: could not find git on PATH", file=sys.stderr)
    sys.exit(127)


GIT = real_git()


def delegate_to_git(args: list[str]) -> None:
    os.execv(GIT, [GIT, *args])


def run_git(args: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [GIT, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and result.returncode != 0:
        if result.stderr:
            print(result.stderr.rstrip(), file=sys.stderr)
        sys.exit(result.returncode)
    return result


def git_text(args: list[str], fallback: str = "") -> str:
    result = run_git(args)
    if result.returncode != 0:
        return fallback
    return result.stdout.strip()


def create_branch(name: str) -> None:
    # git switch -c preserves the staged index and worktree, so the staged
    # changes carry over to the new branch ready to commit.
    run_git(["switch", "-c", name], check=True)


def has_staged_changes() -> bool:
    result = run_git(["diff", "--cached", "--quiet", "--no-ext-diff"])
    if result.returncode == 0:
        return False
    if result.returncode == 1:
        return True
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr)
    sys.exit(result.returncode)
