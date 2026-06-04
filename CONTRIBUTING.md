# Contributing

## Development Setup

```sh
python3 -m pip install -e .
python3 -m unittest discover
python3 -m compileall g gcommit tests
```

## Pull Requests

Keep changes focused. Include:

- Problem and behavior change.
- Tests or a clear reason tests were not needed.
- Install, packaging, or security notes when relevant.

Do not include generated artifacts such as `build/`, `dist/`, `*.egg-info/`, or `__pycache__/`.

## Project Rules

- `gcommit commit` and `gcommit doctor` are the custom commands.
- Other commands should continue to delegate to `git`.
- Keep defaults local-first. The only model endpoint should be the configured Ollama URL.
