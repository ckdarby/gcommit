from __future__ import annotations

from dataclasses import dataclass
import os
import sys

from .config import DEFAULT_DIFF_CHARS
from .git import git_text, has_staged_changes, run_git


@dataclass(frozen=True)
class StagedSnapshot:
    repo: str
    name_status: str
    numstat: str
    stat: str
    patch: str

    @property
    def files(self) -> list[str]:
        return current_paths(self.name_status)


def cap_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text.strip()
    omitted = len(text) - limit
    return text[:limit].rstrip() + f"\n[truncated {omitted} chars]"


def int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return max(1000, int(raw))
    except ValueError:
        return default


def parse_name_status(name_status: str) -> list[tuple[str, list[str]]]:
    entries = []
    for line in name_status.splitlines():
        parts = line.split("\t")
        if not parts or not parts[0]:
            continue
        entries.append((parts[0], parts[1:]))
    return entries


def changed_paths(name_status: str) -> list[str]:
    paths = []
    for _status, entry_paths in parse_name_status(name_status):
        paths.extend(entry_paths)
    return paths


def current_paths(name_status: str) -> list[str]:
    paths = []
    for _status, entry_paths in parse_name_status(name_status):
        if entry_paths:
            paths.append(entry_paths[-1])
    return paths


def build_status_hint(name_status: str) -> str:
    entries = parse_name_status(name_status)
    if not entries:
        return "AUTHORITATIVE FILE STATUS (all staged files): none"

    labels = []
    for status, paths in entries:
        code = status[0]
        path = paths[-1] if paths else ""
        if code == "A":
            label = "added"
        elif code == "M":
            label = "modified"
        elif code == "D":
            label = "deleted"
        elif code == "R":
            label = "renamed"
        elif code == "C":
            label = "copied"
        else:
            label = "changed"
        labels.append(f"{label}: {path}")

    return "AUTHORITATIVE FILE STATUS (all staged files):\n" + "\n".join(labels)


def build_change_packet_text(snapshot: StagedSnapshot, diff_limit: int | None = None) -> str:
    if diff_limit is None:
        diff_limit = int_env("GCOMMIT_DIFF_CHARS", DEFAULT_DIFF_CHARS)

    return "\n".join(
        [
            f"REPOSITORY: {snapshot.repo}",
            "This packet contains staged changes only. It intentionally excludes the previous commit message.",
            "Generate the subject from the staged diff below.",
            build_status_hint(snapshot.name_status),
            "",
            "STAGED NAME STATUS:",
            snapshot.name_status or "(none)",
            "",
            "STAGED NUMSTAT:",
            snapshot.numstat or "(none)",
            "",
            "STAGED STAT:",
            snapshot.stat or "(none)",
            "",
            "STAGED PATCH EXCERPT:",
            cap_text(snapshot.patch or "(none)", diff_limit),
        ]
    )


def build_staged_snapshot() -> StagedSnapshot:
    repo = git_text(["rev-parse", "--show-toplevel"])
    if not repo:
        result = run_git(["rev-parse", "--show-toplevel"])
        if result.stderr:
            print(result.stderr.rstrip(), file=sys.stderr)
        sys.exit(result.returncode or 128)

    if not has_staged_changes():
        print("g commit: no staged changes to summarize", file=sys.stderr)
        print("Stage changes first, or use git commit directly.", file=sys.stderr)
        sys.exit(1)

    diff_flags = ["--find-renames", "--find-copies", "--no-ext-diff"]
    name_status = git_text(["diff", "--cached", "--name-status", *diff_flags])
    numstat = git_text(["diff", "--cached", "--numstat", *diff_flags])
    stat = git_text(["diff", "--cached", "--stat", *diff_flags])
    patch = git_text(["diff", "--cached", "--patch", *diff_flags])

    return StagedSnapshot(repo=repo, name_status=name_status, numstat=numstat, stat=stat, patch=patch)


def build_change_packet() -> tuple[str, str, str]:
    snapshot = build_staged_snapshot()
    return build_change_packet_text(snapshot), snapshot.name_status, snapshot.patch
