from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .config import DEFAULT_OLLAMA_TIMEOUT


MAX_OLLAMA_RESPONSE_BYTES = 10 * 1024 * 1024


def float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return max(1.0, float(raw))
    except ValueError:
        return default


def call_ollama(
    prompt: str,
    model: str,
    base_url: str,
    *,
    schema: dict | None = None,
    num_predict: int = 80,
    temperature: float = 0.1,
) -> str:
    if schema is not None:
        return call_ollama_chat(prompt, model, base_url, schema=schema, num_predict=num_predict, temperature=temperature)

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "keep_alive": "5m",
        "options": {
            "temperature": temperature,
            "top_p": 0.9,
            "num_predict": num_predict,
        },
    }
    url = base_url.rstrip("/") + "/api/generate"
    data = post_ollama_json(url, payload)

    response_text = data.get("response", "")
    if not isinstance(response_text, str) or not response_text:
        raise RuntimeError("Ollama returned an empty response")
    return response_text


def call_ollama_chat(
    prompt: str,
    model: str,
    base_url: str,
    *,
    schema: dict,
    num_predict: int,
    temperature: float,
) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "format": schema,
        "keep_alive": "5m",
        "options": {
            "temperature": temperature,
            "top_p": 0.9,
            "num_predict": num_predict,
        },
    }
    url = base_url.rstrip("/") + "/api/chat"
    data = post_ollama_json(url, payload)

    message = data.get("message", {})
    if not isinstance(message, dict):
        raise RuntimeError("Ollama returned an invalid chat response")
    response_text = message.get("content", "")
    if not isinstance(response_text, str) or not response_text:
        raise RuntimeError("Ollama returned an empty response")
    return response_text


def post_ollama_json(url: str, payload: dict) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    timeout = float_env("GCOMMIT_OLLAMA_TIMEOUT", DEFAULT_OLLAMA_TIMEOUT)

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_OLLAMA_RESPONSE_BYTES + 1)
            if len(raw) > MAX_OLLAMA_RESPONSE_BYTES:
                raise RuntimeError("Ollama returned too much data")
            data = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read(8192).decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach Ollama at {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError(f"Ollama timed out after {timeout:g}s") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Ollama returned invalid JSON") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Ollama returned invalid JSON")
    return data
