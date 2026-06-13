from __future__ import annotations

import sys

from . import __version__
from .config import model_presets_help


HELP = """Usage:
  gcommit commit [options]
  gcommit doctor
  gcommit --version
  gcommit <git-args...>

Commands:
  commit    Generate commit feedback for staged changes, then commit or print it.
  doctor    Check Git, Ollama, the configured model, and PATH setup.

Commit options:
  --print              Print the generated subject without committing.
  --yes, -y            Commit without prompting.
  --edit               Open Git's editor with the generated message.
  --auto               Use deterministic messages when obvious, otherwise one model call.
  --fast               Always use one model call.
  --review             Use slower chunked review for deeper feedback.
  --branch             Create a branch named from the generated subject before committing.
  --model PRESET|MODEL
                       Use tiny, small, medium, large, xlarge, huge, or an Ollama tag.
  --ollama-url URL     Override GCOMMIT_OLLAMA_URL.

Model presets:
{model_presets}
"""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv

    if not args or args[0] in {"-h", "--help", "help"}:
        print(HELP.format(model_presets=model_presets_help()).rstrip())
        return 0
    if args[0] in {"--version", "version"}:
        print(f"gcommit {__version__}")
        return 0
    if args[0] == "doctor":
        from .doctor import doctor

        return doctor(args[1:])
    if args[0] == "commit":
        from .commit import generated_commit

        return generated_commit(args[1:])

    from .git import delegate_to_git

    delegate_to_git(args)
    return 0
