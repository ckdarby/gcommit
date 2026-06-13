from __future__ import annotations

from dataclasses import dataclass, field
import os
import re
import subprocess
import sys
import tempfile

from .config import DEFAULT_MODE, DEFAULT_MODEL, DEFAULT_OLLAMA_URL, normalize_model
from .diff import build_staged_snapshot
from .git import GIT, create_branch, delegate_to_git
from .ollama import call_ollama
from .review import generate_auto_feedback, generate_commit_feedback, generate_fast_feedback
from .subject import GeneratedMessage


@dataclass
class CommitOptions:
    yes: bool = False
    print_only: bool = False
    edit: bool = False
    model: str = field(default_factory=lambda: normalize_model(os.environ.get("GCOMMIT_MODEL", DEFAULT_MODEL)))
    mode: str = field(default_factory=lambda: normalize_mode(os.environ.get("GCOMMIT_MODE", DEFAULT_MODE)))
    ollama_url: str = field(default_factory=lambda: os.environ.get("GCOMMIT_OLLAMA_URL", DEFAULT_OLLAMA_URL))
    branch: bool = False
    git_args: list[str] = field(default_factory=list)


INCOMPATIBLE_EXACT = {
    "-a",
    "--all",
    "-p",
    "--patch",
    "--interactive",
    "-i",
    "--include",
    "-o",
    "--only",
    "--amend",
    "--dry-run",
    "--short",
    "--branch",
    "--porcelain",
    "--long",
    "--null",
    "-z",
    "--no-edit",
    "-m",
    "--message",
    "-F",
    "--file",
    "-C",
    "--reuse-message",
    "-c",
    "--reedit-message",
    "--fixup",
    "--squash",
    "-t",
    "--template",
}

INCOMPATIBLE_PREFIXES = (
    "-m",
    "-F",
    "-C",
    "-c",
    "--message=",
    "--file=",
    "--reuse-message=",
    "--reedit-message=",
    "--fixup=",
    "--squash=",
    "--template=",
)

COMPATIBLE_NO_VALUE = {
    "-n",
    "--no-verify",
    "-s",
    "--signoff",
    "-S",
    "--gpg-sign",
    "--no-gpg-sign",
    "--status",
    "--no-status",
    "-v",
    "--verbose",
    "-q",
    "--quiet",
    "--allow-empty",
}

COMPATIBLE_VALUE = {
    "--author",
    "--date",
    "--cleanup",
    "--trailer",
}

COMPATIBLE_PREFIXES = (
    "--author=",
    "--date=",
    "--cleanup=",
    "--trailer=",
    "--gpg-sign=",
    "-S",
)


def normalize_mode(value: str) -> str:
    mode = value.strip().lower()
    if mode in {"auto", "fast", "review"}:
        return mode
    print("g commit: mode must be one of auto, fast, review", file=sys.stderr)
    sys.exit(2)


def parse_commit_args(args: list[str]) -> CommitOptions | None:
    options = CommitOptions()

    i = 0
    while i < len(args):
        arg = args[i]

        if arg in ("--yes", "-y"):
            options.yes = True
        elif arg == "--print":
            options.print_only = True
        elif arg == "--edit":
            options.edit = True
        elif arg == "--auto":
            options.mode = "auto"
        elif arg == "--fast":
            options.mode = "fast"
        elif arg == "--review":
            options.mode = "review"
        elif arg == "--mode":
            i += 1
            if i >= len(args):
                print("g commit: --mode requires a value", file=sys.stderr)
                sys.exit(2)
            options.mode = normalize_mode(args[i])
        elif arg.startswith("--mode="):
            options.mode = normalize_mode(arg.split("=", 1)[1])
        elif arg == "--model":
            i += 1
            if i >= len(args):
                print("g commit: --model requires a value", file=sys.stderr)
                sys.exit(2)
            options.model = normalize_model(args[i])
        elif arg.startswith("--model="):
            options.model = normalize_model(arg.split("=", 1)[1])
        elif arg == "--ollama-url":
            i += 1
            if i >= len(args):
                print("g commit: --ollama-url requires a value", file=sys.stderr)
                sys.exit(2)
            options.ollama_url = args[i]
        elif arg.startswith("--ollama-url="):
            options.ollama_url = arg.split("=", 1)[1]
        elif arg == "--branch":
            options.branch = True
        elif arg == "--" or arg in INCOMPATIBLE_EXACT or arg.startswith(INCOMPATIBLE_PREFIXES):
            return None
        elif arg in COMPATIBLE_NO_VALUE or arg.startswith(COMPATIBLE_PREFIXES):
            options.git_args.append(arg)
        elif arg in COMPATIBLE_VALUE:
            i += 1
            if i >= len(args):
                print(f"g commit: {arg} requires a value", file=sys.stderr)
                sys.exit(2)
            options.git_args.extend([arg, args[i]])
        else:
            return None

        i += 1

    return options


def branch_name_from_subject(subject: str) -> str:
    # Derive a branch name from a Conventional Commits subject such as
    # "feat(auth): add login" -> "feat/add-login". The type becomes the prefix,
    # any scope is dropped, and the description is slugified.
    match = re.match(
        r"^(build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)(?:\([^)]*\))?!?:\s*(.*)$",
        subject,
        flags=re.I,
    )
    if match:
        prefix = match.group(1).lower()
        description = match.group(2)
    else:
        prefix = "change"
        description = subject

    slug = re.sub(r"[^a-z0-9]+", "-", description.lower()).strip("-")
    slug = "-".join(slug.split("-")[:6])
    if not slug:
        return prefix
    return f"{prefix}/{slug}"


def commit_with_message(
    subject: str,
    git_args: list[str],
    edit: bool = False,
    body: str = "",
    branch: bool = False,
) -> int:
    if branch:
        create_branch(branch_name_from_subject(subject))
    message_file = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
            message_file = handle.name
            handle.write(subject)
            handle.write("\n")
            if body:
                handle.write("\n")
                handle.write(body.rstrip())
                handle.write("\n")

        args = [GIT, "commit", *git_args]
        if edit:
            args.append("--edit")
        args.extend(["--file", message_file])
        return subprocess.call(args)
    finally:
        if message_file:
            try:
                os.unlink(message_file)
            except OSError:
                pass


def print_generated_message(message: GeneratedMessage) -> None:
    if message.model_text:
        print("\nModel output:")
        for line in message.model_text.splitlines():
            print(f"  {line}" if line else "")
    else:
        print("\nDeterministic subject:")
        print(f"  {message.subject}")

    if message.summary or message.risks or message.test_suggestions:
        print("\nCommit feedback:")
        if message.summary:
            print(f"  Summary: {message.summary}")
        if message.risks:
            print("  Risks:")
            for risk in message.risks:
                print(f"    - {risk}")
        if message.test_suggestions:
            print("  Test suggestions:")
            for suggestion in message.test_suggestions:
                print(f"    - {suggestion}")
        if message.confidence:
            print(f"  Confidence: {message.confidence}")

    if message.used_fallback and message.model_text:
        if message.fallback_reason:
            print("\nFallback reason:")
            print(f"  {message.fallback_reason}")
        print("\nUsing fallback subject:")
        print(f"  {message.subject}")
        if message.rejected_message is not None:
            print("\nRejected AI subject:")
            print(f"  {message.rejected_message.subject}")
            if message.rejected_message.body:
                print("\nRejected AI body:")
                for line in message.rejected_message.body.splitlines():
                    print(f"  {line}" if line else "")
    elif not message.used_fallback:
        print("\nCommit subject:")
        print(f"  {message.subject}")

    if message.body:
        print("\nCommit body:")
        for line in message.body.splitlines():
            print(f"  {line}" if line else "")

    print()


def commit_prompt(message: GeneratedMessage) -> str:
    if message.rejected_message is not None:
        return "Commit fallback subject? [y/N/e/r/u=use AI anyway] "
    return "Commit with this subject? [y/N/e/r] "


def rejected_subject(message: GeneratedMessage) -> str:
    if message.rejected_message is not None:
        return message.rejected_message.subject
    return message.subject


def generated_commit(args: list[str]) -> int:
    options = parse_commit_args(args)
    if options is None:
        delegate_to_git(["commit", *args])

    snapshot = build_staged_snapshot()
    rejected: list[str] = []

    while True:
        try:
            message = generate_commit_message(
                snapshot,
                options.model,
                options.ollama_url,
                options.mode,
                rejected,
                call_ollama,
            )
        except RuntimeError as exc:
            print(f"g commit: {exc}", file=sys.stderr)
            print(
                f"Check that Ollama is running and the model is pulled: ollama pull {options.model}",
                file=sys.stderr,
            )
            return 1

        if options.print_only:
            print(message.subject)
            return 0

        if options.yes:
            return commit_with_message(
                message.subject, options.git_args, edit=options.edit, body=message.body, branch=options.branch
            )

        if not sys.stdin.isatty():
            print(message.subject)
            print("g commit: refusing to commit without a TTY prompt; use --yes to accept", file=sys.stderr)
            return 1

        print_generated_message(message)
        try:
            answer = input(commit_prompt(message)).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.")
            return 130

        if answer in ("y", "yes"):
            return commit_with_message(
                message.subject, options.git_args, edit=False, body=message.body, branch=options.branch
            )
        if answer in ("u", "use", "use anyway") and message.rejected_message is not None:
            return commit_with_message(
                message.rejected_message.subject,
                options.git_args,
                edit=False,
                body=message.rejected_message.body,
                branch=options.branch,
            )
        if answer in ("e", "edit"):
            return commit_with_message(
                message.subject, options.git_args, edit=True, body=message.body, branch=options.branch
            )
        if answer in ("r", "regen", "regenerate"):
            rejected.append(rejected_subject(message))
            continue

        print("Aborted.")
        return 1


def generate_commit_message(snapshot, model: str, ollama_url: str, mode: str, rejected: list[str], model_client) -> GeneratedMessage:
    if mode == "review":
        return generate_commit_feedback(snapshot, model, ollama_url, rejected, model_client)
    if mode == "fast":
        return generate_fast_feedback(snapshot, model, ollama_url, rejected, model_client)
    return generate_auto_feedback(snapshot, model, ollama_url, rejected, model_client)
