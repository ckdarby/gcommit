from __future__ import annotations

from dataclasses import dataclass
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

from . import __version__
from .config import DEFAULT_MODEL, DEFAULT_OLLAMA_URL, normalize_model


MAX_TAGS_RESPONSE_BYTES = 1024 * 1024

DOCTOR_HELP = """Usage:
  gcommit doctor [--model PRESET|MODEL] [--ollama-url URL]

Checks Git, Ollama, the configured model, and whether gcommit is on PATH.
"""


@dataclass(frozen=True)
class Check:
    status: str
    name: str
    detail: str
    fix: str = ""


def doctor(argv: list[str] | None = None) -> int:
    args = [] if argv is None else argv
    if args and args[0] in {"-h", "--help", "help"}:
        print(DOCTOR_HELP.rstrip())
        return 0

    model = normalize_model(os.environ.get("GCOMMIT_MODEL", DEFAULT_MODEL))
    ollama_url = os.environ.get("GCOMMIT_OLLAMA_URL", DEFAULT_OLLAMA_URL)

    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--model":
            i += 1
            if i >= len(args):
                print("gcommit doctor: --model requires a value", file=sys.stderr)
                return 2
            model = normalize_model(args[i])
        elif arg.startswith("--model="):
            model = normalize_model(arg.split("=", 1)[1])
        elif arg == "--ollama-url":
            i += 1
            if i >= len(args):
                print("gcommit doctor: --ollama-url requires a value", file=sys.stderr)
                return 2
            ollama_url = args[i]
        elif arg.startswith("--ollama-url="):
            ollama_url = arg.split("=", 1)[1]
        else:
            print(f"gcommit doctor: unknown option: {arg}", file=sys.stderr)
            return 2
        i += 1

    checks = run_checks(model, ollama_url)
    print(f"gcommit {__version__} doctor\n")
    for check in checks:
        print(f"{check.status:<4} {check.name:<12} {check.detail}")
        if check.fix:
            print(f"     Fix: {check.fix}")

    failed = any(check.status == "FAIL" for check in checks)
    if failed:
        print("\nOne or more required checks failed.")
        return 1

    warnings = any(check.status == "WARN" for check in checks)
    print("\nReady to use." if not warnings else "\nReady to use, with warnings.")
    return 0


def run_checks(model: str, ollama_url: str) -> list[Check]:
    checks = [
        check_python(),
        check_git(),
        check_ollama_cli(),
    ]

    models, api_check = check_ollama_api(ollama_url)
    checks.append(api_check)
    checks.append(check_model(model, models, api_check.status))
    checks.append(check_installed_command())
    return checks


def check_python() -> Check:
    version = platform.python_version()
    if sys.version_info >= (3, 10):
        return Check("OK", "Python", version)
    return Check("FAIL", "Python", version, "Install Python 3.10 or newer.")


def check_git() -> Check:
    git = shutil.which("git")
    if not git:
        return Check("FAIL", "Git", "git was not found on PATH", "Install Git and open a new terminal.")

    result = subprocess.run(
        [git, "--version"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "git --version failed"
        return Check("FAIL", "Git", detail, "Fix Git installation and PATH.")
    return Check("OK", "Git", f"{result.stdout.strip()} ({git})")


def check_ollama_cli() -> Check:
    ollama = shutil.which("ollama")
    if not ollama:
        return Check("FAIL", "Ollama CLI", "ollama was not found on PATH", "Install Ollama from https://ollama.com/download.")
    return Check("OK", "Ollama CLI", ollama)


def check_ollama_api(base_url: str) -> tuple[list[str], Check]:
    tags_url = base_url.rstrip("/") + "/api/tags"
    request = urllib.request.Request(tags_url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            raw = response.read(MAX_TAGS_RESPONSE_BYTES + 1)
            if len(raw) > MAX_TAGS_RESPONSE_BYTES:
                return [], Check("FAIL", "Ollama API", f"{tags_url} returned too much data", "Restart Ollama and try again.")
            payload = json.loads(raw.decode("utf-8"))
    except urllib.error.URLError as exc:
        return [], Check("FAIL", "Ollama API", f"could not reach {tags_url}: {exc.reason}", "Start Ollama and try again.")
    except TimeoutError:
        return [], Check("FAIL", "Ollama API", f"timed out reaching {tags_url}", "Start Ollama and try again.")
    except json.JSONDecodeError:
        return [], Check("FAIL", "Ollama API", f"{tags_url} returned invalid JSON", "Restart Ollama and try again.")

    if not isinstance(payload, dict):
        return [], Check("FAIL", "Ollama API", f"{tags_url} returned an invalid response", "Restart Ollama and try again.")

    models = model_names_from_tags(payload)
    return models, Check("OK", "Ollama API", f"{base_url.rstrip('/')} ({len(models)} models)")


def check_model(model: str, available_models: list[str], api_status: str) -> Check:
    if api_status != "OK":
        return Check("FAIL", "Model", model, "Start Ollama, then run: ollama pull " + model)
    if model_is_available(model, available_models):
        return Check("OK", "Model", model)
    return Check("FAIL", "Model", f"{model} is not installed", "ollama pull " + model)


def check_installed_command() -> Check:
    command = shutil.which("gcommit")
    if command:
        return Check("OK", "Command", command)
    return Check("WARN", "Command", "gcommit is not on PATH", "Install with: pipx install gcommit")


def model_names_from_tags(payload: dict) -> list[str]:
    models = payload.get("models", [])
    if not isinstance(models, list):
        return []

    names = []
    for item in models:
        if not isinstance(item, dict):
            continue
        for key in ("name", "model"):
            value = item.get(key)
            if isinstance(value, str) and value and value not in names:
                names.append(value)
    return names


def model_is_available(model: str, available_models: list[str]) -> bool:
    if model in available_models:
        return True
    if ":" not in model:
        return any(name == model or name.startswith(model + ":") for name in available_models)
    return False
