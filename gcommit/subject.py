from __future__ import annotations

from dataclasses import dataclass, field
import os
import re

from .diff import changed_paths, parse_name_status


@dataclass(frozen=True)
class GeneratedMessage:
    subject: str
    model_text: str
    used_fallback: bool = False
    fallback_reason: str = ""
    body: str = ""
    summary: str = ""
    risks: list[str] = field(default_factory=list)
    test_suggestions: list[str] = field(default_factory=list)
    confidence: str = "low"
    files_covered: list[str] = field(default_factory=list)
    rejected_message: GeneratedMessage | None = None


DEPENDENCY_FILES = {
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "requirements.txt",
}

CATEGORY_LABELS = {
    "ci": "CI",
    "data": "data",
    "dependencies": "dependencies",
    "docs": "docs",
    "tests": "tests",
}

CATEGORY_ORDER = ("docs", "ci", "tests", "dependencies", "data")

CATEGORY_KEYWORDS = {
    "ci": {"actions", "ci", "github", "workflow", "workflows"},
    "data": {"data"},
    "dependencies": {"dependencies", "dependency", "deps"},
    "docs": {"doc", "docs", "documentation", "readme"},
    "tests": {"test", "tests"},
}

# Conventional Commits prefix: type(optional scope)!: at the start of a subject.
CONVENTIONAL_PREFIX = re.compile(
    r"^(?:build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)(?:\([^)]*\))?!?:\s+",
    re.I,
)


def readable_name(path: str) -> str:
    base = os.path.basename(path.rstrip("/"))
    if not base:
        base = path.rstrip("/").split("/")[-1]
    stem, _ext = os.path.splitext(base)
    name = stem or base
    lowered = name.lower()
    if lowered in {"readme", "license", "changelog"}:
        return lowered.upper()
    name = re.sub(r"[_-]+", " ", name).strip()
    return name or base


def path_category(path: str) -> str | None:
    lowered = path.lower()
    base = os.path.basename(lowered)

    if lowered.startswith(".github/workflows/"):
        return "ci"
    if base.startswith("readme") or lowered.startswith(("docs/", "doc/")) or "/docs/" in lowered:
        return "docs"
    if "test" in lowered:
        return "tests"
    if base in DEPENDENCY_FILES:
        return "dependencies"
    if lowered.endswith((".json", ".tres", ".tscn")):
        return "data"
    return None


def changed_categories(paths: list[str], require_all: bool = False) -> list[str]:
    categories = []
    for path in paths:
        category = path_category(path)
        if category is None:
            if require_all:
                return []
            continue
        if category not in categories:
            categories.append(category)
    return categories


def format_category_subject(categories: list[str]) -> str:
    categories = sorted(categories, key=lambda category: CATEGORY_ORDER.index(category))
    labels = [CATEGORY_LABELS[category] for category in categories]
    if len(labels) == 1:
        return f"Update {labels[0]}"
    if len(labels) == 2:
        return f"Update {labels[0]} and {labels[1]}"
    return "Update project files"


def subject_categories(subject: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9]+", subject.lower()))
    categories = set()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if words & keywords:
            categories.add(category)
    return categories


def fallback_subject(name_status: str, patch: str) -> str:
    entries = parse_name_status(name_status)
    paths = changed_paths(name_status)
    statuses = {status[0] for status, _paths in entries}
    top_dirs = {path.split("/", 1)[0] for path in paths if "/" in path}

    if statuses == {"A"} and "gcommit" in top_dirs and "g" in paths:
        return "Add gcommit"

    if len(paths) == 1:
        action = "Update"
        if "A" in statuses:
            action = "Add"
        elif "D" in statuses:
            action = "Remove"
        elif "R" in statuses:
            action = "Rename"
        return f"{action} {readable_name(paths[0])}"

    categories = changed_categories(paths, require_all=True)
    if categories:
        return format_category_subject(categories)

    first_dirs = [path.split("/", 1)[0] for path in paths]
    if all("/" in path for path in paths) and len(set(first_dirs)) == 1:
        return f"Update {readable_name(first_dirs[0])}"

    if statuses == {"A"}:
        return "Add files"
    if statuses == {"D"}:
        return "Remove files"
    return "Update files"


def subject_is_grounded(subject: str, name_status: str, patch: str, fallback: str) -> bool:
    # Strip a leading Conventional Commits prefix so the grounding checks run
    # against the human-readable description, not the type/scope tag.
    description = CONVENTIONAL_PREFIX.sub("", subject, count=1)
    lowered = description.lower()
    statuses = {status[0] for status, _paths in parse_name_status(name_status)}
    paths = changed_paths(name_status)

    bad_phrases = (
        "staged changes",
        "staging changes",
        "head branch",
        "current branch",
        "repository",
        "repo",
        "current commit",
        "file called",
        "the changes",
        "as follows",
    )
    if any(phrase in lowered for phrase in bad_phrases):
        return False
    if "`" in description or ":" in description:
        return False
    if "new file" in lowered and "A" not in statuses:
        return False

    modified_extensions = tuple(
        os.path.basename(path).lower()
        for status, entry_paths in parse_name_status(name_status)
        for path in entry_paths
        if status.startswith("M") and os.path.splitext(path)[1]
    )
    if lowered.startswith("add ") and any(name in lowered for name in modified_extensions):
        return False

    path_names = {readable_name(path).lower() for path in paths}
    path_basenames = {os.path.basename(path).lower() for path in paths}
    known_words = set()
    for value in path_names | path_basenames:
        known_words.update(re.findall(r"[a-z0-9]+", value))
    known_words.update(re.findall(r"[a-z0-9]+", patch.lower()))

    subject_words = [
        word
        for word in re.findall(r"[a-z0-9]+", lowered)
        if word
        not in {
            "add",
            "fix",
            "update",
            "remove",
            "rename",
            "refactor",
            "tune",
            "adjust",
            "data",
            "file",
            "files",
        }
    ]
    if subject_words and not any(word in known_words for word in subject_words):
        return False

    changed_subject_categories = set(changed_categories(paths))
    mentioned_subject_categories = subject_categories(description)
    if len(changed_subject_categories) > 1 and mentioned_subject_categories:
        if not changed_subject_categories.issubset(mentioned_subject_categories):
            return False

    return True


def build_prompt(change_packet: str, rejected: list[str]) -> str:
    reject_block = ""
    if rejected:
        reject_block = "\nAvoid these rejected subjects:\n" + "\n".join(f"- {item}" for item in rejected)

    return f"""Write a single Conventional Commits subject line for the staged changes.

Focus on the bigger picture: describe the overall intent and outcome of the
change, not a literal list of edited lines or files. Ask what this change
accomplishes as a whole, then say that.

Format:
- Use the form: type(optional scope): description
- Choose type from: feat, fix, refactor, perf, docs, test, build, ci, chore.
  Use feat for new behavior, fix for bug fixes, refactor for restructuring with
  no behavior change, docs for documentation, test for tests, chore for tooling
  and maintenance.
- Scope is optional; use it only when one clear area dominates (e.g. feat(auth):).
- Write the description in imperative mood, lowercase first word, no period.

Rules:
- Return exactly one line. No markdown, no quotes.
- Keep the whole line under 72 characters when that still covers the change.
- Account for every staged area; do not summarize only one file when multiple
  areas changed. Pick the type that fits the dominant intent.
- Ignore the previous commit completely. Do not say "initial commit".
- Do not quote literal diff text unless it is the actual feature.
- File status is authoritative. Do not call a modified file new or added.
- Never mention HEAD, branch, repository, repo, staged changes, or current commit.

{reject_block}

Change packet:
{change_packet}
"""


def sanitize_subject(text: str, name_status: str = "") -> str:
    text = text.replace("\r", "\n").strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("model returned an empty commit subject")

    subject = lines[0]
    subject = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", subject)
    subject = re.sub(r"^(commit|subject|summary)( message)?:\s*", "", subject, flags=re.I)
    subject = re.sub(r"^initial commit for (the )?", "Add ", subject, flags=re.I)
    subject = re.sub(r"\bnew file:\s*", "", subject, flags=re.I)
    subject = re.sub(r"\bnew file\b", "file", subject, flags=re.I)
    subject = re.sub(
        r"\s+(to|from|in|on) (the )?(HEAD branch|current branch|repository|repo|staged changes|staging changes|current commit).*$",
        "",
        subject,
        flags=re.I,
    )
    subject = re.sub(r"^[-*]\s+", "", subject)
    subject = subject.replace('"', "").replace("'", "")
    subject = re.sub(r"\s+", " ", subject).strip("` ")
    subject = subject.rstrip(".")

    statuses = {status[0] for status, _ in parse_name_status(name_status)}
    if "A" not in statuses and re.match(r"^add\s+.+\.(tres|tscn|json|png|import)\b", subject, flags=re.I):
        subject = re.sub(r"^add\b", "Update", subject, flags=re.I)

    if not subject:
        raise RuntimeError("model returned an empty commit subject")
    return subject


def generate_message(
    change_packet: str,
    name_status: str,
    patch: str,
    model: str,
    base_url: str,
    rejected: list[str],
    model_client,
) -> GeneratedMessage:
    fallback = fallback_subject(name_status, patch)
    prompt = build_prompt(change_packet, rejected)
    raw = model_client(prompt, model, base_url)
    model_text = raw.strip()
    subject = sanitize_subject(raw, name_status)
    if not subject_is_grounded(subject, name_status, patch, fallback):
        return GeneratedMessage(fallback, model_text, used_fallback=True)
    return GeneratedMessage(subject, model_text)


def generate_subject(
    change_packet: str,
    name_status: str,
    patch: str,
    model: str,
    base_url: str,
    rejected: list[str],
    model_client,
) -> str:
    return generate_message(change_packet, name_status, patch, model, base_url, rejected, model_client).subject
