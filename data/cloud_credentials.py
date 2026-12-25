"""Load cloud API keys and provider settings from environment or .env.local."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env.local"
MYR_PER_USD = 4.20

# Provider endpoints and reference pricing (USD per 1M input/output tokens, Nov 2026)
PROVIDERS = {
    "local": {
        "base_url": "http://127.0.0.1:1234/v1",
        "key_env": "LM_STUDIO_API_TOKEN",
        "default_model": "qwen3-1.7b",
        "models": ["qwen3-1.7b"],
        "pricing": {"qwen3-1.7b": (0.0, 0.0)},
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "native_base": "https://generativelanguage.googleapis.com/v1beta",
        "key_env": "GEMINI_API_KEY",
        "default_model": "gemini-3.8-flash",
        "models": ["gemini-3.8-flash", "gemini-3.5-flash-lite"],
        "embedding_model": "gemini-embedding-001",
        "stt_models": ["gemini-3.5-flash-lite", "gemini-3.8-flash"],
        "pricing": {
            "gemini-3.8-flash": (0.30, 2.50),
            "gemini-3.5-flash-lite": (0.10, 0.40),
            "gemini-embedding-001": (0.15, 0.0),
        },
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "key_env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-flash",
        "models": ["deepseek-flash"],
        "pricing": {
            "deepseek-flash": (0.28, 0.42),
            "deepseek-chat": (0.28, 0.42),
        },
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "default_model": "openai/gpt-oss-120b",
        "models": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"],
        "stt_models": ["whisper-large-v3-turbo"],
        "pricing": {
            "openai/gpt-oss-120b": (0.15, 0.60),
            "qwen/qwen3.8-27b": (0.29, 0.59),
            "whisper-large-v3-turbo": (0.04, 0.0),  # USD per audio hour
        },
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "key_env": "OPENAI_API_KEY",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4.1-mini"],
        "embedding_model": "text-embedding-3-small",
        "stt_models": ["gpt-4o-mini-transcribe"],
        "pricing": {
            "gpt-4o-mini": (0.15, 0.60),
            "gpt-4.1-mini": (0.40, 1.60),
            "text-embedding-3-small": (0.02, 0.0),
            "gpt-4o-mini-transcribe": (0.18, 0.0),  # USD per audio hour (~$0.003/min)
        },
    },
}


def read_env_local() -> dict[str, str]:
    values: dict[str, str] = {}
    if not ENV_FILE.exists():
        return values
    try:
        for raw in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                values[k] = v
    except OSError:
        return values
    return values


def get_setting(name: str, default: str = "") -> str:
    env_val = os.environ.get(name, "").strip()
    if env_val:
        return env_val
    return read_env_local().get(name, default).strip()


def get_api_key(provider: str) -> str:
    spec = PROVIDERS.get(provider)
    if not spec:
        return ""
    return get_setting(spec["key_env"], "")


def active_llm() -> tuple[str, str, str, str]:
    """Return (provider, base_url, api_key, default_model) for live runtime."""
    provider = get_setting("LLM_PROVIDER", "local").lower()
    if provider not in PROVIDERS:
        provider = "local"
    spec = PROVIDERS[provider]
    base_url = get_setting("LLM_API_BASE", spec["base_url"]).rstrip("/")
    api_key = get_api_key(provider)
    model = get_setting("LLM_MODEL", spec["default_model"])
    return provider, base_url, api_key, model


def active_stt() -> tuple[str, str, str]:
    """Return (provider, api_key, model) for live STT."""
    provider = get_setting("STT_PROVIDER", "local").lower()
    if provider not in ("local", "gemini", "groq", "openai"):
        provider = "local"
    if provider == "local":
        return "local", "", "faster-whisper-base"
    spec = PROVIDERS[provider]
    default_m = (spec.get("stt_models") or [""])[0]
    return provider, get_api_key(provider), get_setting("STT_MODEL", default_m)


def active_embedding() -> tuple[str, str, str]:
    """Return (provider, api_key, model) for live RAG embeddings."""
    provider = get_setting("EMBEDDING_PROVIDER", "local").lower()
    if provider not in ("local", "gemini", "openai"):
        provider = "local"
    if provider == "local":
        return "local", "", "intfloat/multilingual-e5-small"
    spec = PROVIDERS[provider]
    default_m = spec.get("embedding_model", "")
    return provider, get_api_key(provider), get_setting("EMBEDDING_MODEL", default_m)


def active_tts() -> tuple[str, str, str]:
    """Return (provider, api_key, model) for live TTS."""
    provider = get_setting("TTS_PROVIDER", "edge").lower()
    if provider not in ("edge", "gemini", "openai"):
        provider = "edge"
    if provider == "edge":
        return "edge", "", "ms-MY-YasminNeural"
    default_m = "gemini-3.8-flash-lite-tts" if provider == "gemini" else "gpt-4o-mini-tts"
    return provider, get_api_key(provider), get_setting("TTS_MODEL", default_m)


def configured_providers() -> list[str]:
    """List cloud providers that currently have a non-empty API key."""
    return [p for p in ("gemini", "deepseek", "groq", "openai") if get_api_key(p)]


def token_cost_usd(provider: str, model: str, prompt_tokens: int, completion_tokens: int) -> float:
    prices = PROVIDERS.get(provider, {}).get("pricing", {}).get(model, (0.0, 0.0))
    return (prompt_tokens * prices[0] + completion_tokens * prices[1]) / 1_000_000.0


def audio_cost_usd(provider: str, model: str, duration_sec: float) -> float:
    if provider == "gemini":
        # Gemini audio ~32 tokens/sec input + ~50 text tokens output
        return token_cost_usd(provider, model, int(duration_sec * 32) + 80, 60)
    per_hour = PROVIDERS.get(provider, {}).get("pricing", {}).get(model, (0.0, 0.0))[0]
    return (duration_sec / 3600.0) * per_hour
