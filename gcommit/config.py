DEFAULT_MODEL = "qwen2.5-coder:1.5b"
DEFAULT_MODE = "auto"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_DIFF_CHARS = 16000
DEFAULT_FAST_CHARS = 12000
DEFAULT_FAST_OUTPUT_TOKENS = 500
DEFAULT_OLLAMA_TIMEOUT = 120.0
DEFAULT_REVIEW_CHARS = 12000
DEFAULT_REVIEW_MAX_CHUNKS = 20
DEFAULT_REVIEW_OUTPUT_TOKENS = 800

MODEL_PRESETS = {
    "tiny": "qwen2.5-coder:0.5b",
    "small": "qwen2.5-coder:1.5b",
    "medium": "qwen2.5-coder:3b",
    "large": "qwen2.5-coder:7b",
    "xlarge": "qwen2.5-coder:14b",
    "huge": "qwen2.5-coder:32b",
}

def normalize_model(value: str) -> str:
    model = value.strip()
    if not model:
        return DEFAULT_MODEL
    return MODEL_PRESETS.get(model.lower(), model)


def model_presets_help() -> str:
    return "\n".join(f"  {name:<7} {model}" for name, model in MODEL_PRESETS.items())
