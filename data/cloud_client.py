"""Stdlib HTTP client for Cloud & Local LLM, Embedding, and Speech APIs."""

from __future__ import annotations

import base64
import json
import time
import uuid
import wave
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from data.cloud_credentials import (
    MYR_PER_USD,
    PROVIDERS,
    audio_cost_usd,
    get_api_key,
    token_cost_usd,
)


def _is_loopback(url: str) -> bool:
    return url.startswith("http://127.0.0.1") or url.startswith("http://localhost")


def _http_json(url: str, payload: dict | None, headers: dict[str, str], timeout: int = 60, retries: int = 3) -> dict:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    last_err: Exception | None = None
    for attempt in range(retries):
        req = Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
        try:
            if _is_loopback(url):
                resp_ctx = build_opener(ProxyHandler({})).open(req, timeout=timeout)
            else:
                resp_ctx = urlopen(req, timeout=timeout)
            with resp_ctx as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                pass
            last_err = RuntimeError(f"HTTP {exc.code} from {url}: {err_body}")
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise last_err
        except (URLError, TimeoutError, OSError) as exc:
            last_err = RuntimeError(f"Network error calling {url}: {exc}")
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise last_err
    raise last_err or RuntimeError(f"Request failed: {url}")


def chat_completion(
    provider: str,
    model: str,
    messages: list[dict],
    response_format: dict | None = None,
    temperature: float = 0.0,
    max_tokens: int = 256,
    timeout: int = 60,
) -> dict:
    spec = PROVIDERS[provider]
    api_key = get_api_key(provider)
    if provider != "local" and not api_key:
        raise RuntimeError(f"Missing API key for provider '{provider}'.")

    headers = {"Content-Type": "application/json", "User-Agent": "SuaraKlinik-Eval/0.8"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    eff_tokens = max(max_tokens, 768) if any(k in model.lower() for k in ("gpt-oss", "qwen3", "gemini-3")) else max_tokens
    payload: dict = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": eff_tokens,
        "stream": False,
    }
    if response_format is not None:
        # DeepSeek and Groq work most reliably with json_object when strict json_schema varies
        if provider in ("deepseek", "groq") and response_format.get("type") == "json_schema":
            payload["response_format"] = {"type": "json_object"}
        else:
            payload["response_format"] = response_format

    t0 = time.perf_counter()
    try:
        data = _http_json(spec["base_url"] + "/chat/completions", payload, headers, timeout=timeout)
    except RuntimeError as exc:
        if "json_validate_failed" in str(exc) and "response_format" in payload:
            fallback_payload = {k: v for k, v in payload.items() if k != "response_format"}
            data = _http_json(spec["base_url"] + "/chat/completions", fallback_payload, headers, timeout=timeout)
        else:
            raise
    elapsed = round(time.perf_counter() - t0, 3)

    choice = data["choices"][0]
    content = (choice.get("message", {}).get("content") or "").strip()
    # Strip <think>...</think> blocks if a reasoning model emits them (e.g. Groq qwen3-32b)
    if "<think>" in content and "</think>" in content:
        content = content.split("</think>", 1)[1].strip()

    usage = data.get("usage") or {}
    ptok = int(usage.get("prompt_tokens") or 0)
    ctok = int(usage.get("completion_tokens") or 0)
    cost_usd = token_cost_usd(provider, model, ptok, ctok)
    return {
        "content": content,
        "model_returned": str(data.get("model") or model),
        "finish_reason": str(choice.get("finish_reason") or ""),
        "prompt_tokens": ptok,
        "completion_tokens": ctok,
        "latency_s": elapsed,
        "cost_usd": cost_usd,
        "cost_rm": cost_usd * MYR_PER_USD,
    }


def embed_texts(provider: str, model: str, texts: list[str], timeout: int = 60) -> dict:
    spec = PROVIDERS[provider]
    api_key = get_api_key(provider)
    if not api_key:
        raise RuntimeError(f"Missing API key for embedding provider '{provider}'.")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "SuaraKlinik-Eval/0.8",
    }
    t0 = time.perf_counter()
    if provider == "gemini":
        # Native Google AI Studio batchEmbedContents for reliability
        url = f"{spec['native_base']}/models/{model}:batchEmbedContents?key={api_key}"
        req_items = [
            {"model": f"models/{model}", "content": {"parts": [{"text": t}]}}
            for t in texts
        ]
        data = _http_json(url, {"requests": req_items}, {"Content-Type": "application/json"}, timeout=timeout)
        vectors = [item["values"] for item in data["embeddings"]]
        ptok = sum(max(1, len(t) // 4) for t in texts)
    else:
        data = _http_json(spec["base_url"] + "/embeddings", {"model": model, "input": texts}, headers, timeout=timeout)
        vectors = [row["embedding"] for row in sorted(data["data"], key=lambda x: x["index"])]
        ptok = int((data.get("usage") or {}).get("prompt_tokens") or sum(max(1, len(t) // 4) for t in texts))

    elapsed = round(time.perf_counter() - t0, 3)
    cost_usd = token_cost_usd(provider, model, ptok, 0)
    return {
        "vectors": vectors,
        "prompt_tokens": ptok,
        "latency_s": elapsed,
        "cost_usd": cost_usd,
        "cost_rm": cost_usd * MYR_PER_USD,
    }


def _wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate() or 16000)


def _multipart_upload_bytes(
    url: str, api_key: str, fields: dict[str, str], file_field: str, filename: str, raw_bytes: bytes, timeout: int
) -> dict:
    boundary = f"----SuaraKlinik{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\n"
        f"Content-Type: audio/wav\r\n\r\n".encode("utf-8")
        + raw_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "User-Agent": "SuaraKlinik-Eval/0.8",
    }
    for attempt in range(3):
        req = Request(url, data=body, headers=headers, method="POST")
        try:
            with urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            err = exc.read().decode("utf-8", errors="ignore")[:300]
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code} uploading audio to {url}: {err}")
    raise RuntimeError(f"Audio upload failed: {url}")


def transcribe_wav_bytes(
    provider: str, model: str, wav_bytes: bytes, duration: float, language: str = "ms", timeout: int = 90
) -> dict:
    spec = PROVIDERS[provider]
    api_key = get_api_key(provider)
    if not api_key:
        raise RuntimeError(f"Missing API key for STT provider '{provider}'.")

    t0 = time.perf_counter()
    if provider == "gemini":
        b64 = base64.b64encode(wav_bytes).decode("ascii")
        url = f"{spec['native_base']}/models/{model}:generateContent?key={api_key}"
        prompt = (
            "Transcribe this Malaysian clinic audio verbatim in Bahasa Melayu and English code-mixing. "
            "Return ONLY the spoken transcript with no explanations. "
            "If there is only silence or background noise with no speech, return an empty string."
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "audio/wav", "data": b64}}]}],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 200},
        }
        data = _http_json(url, payload, {"Content-Type": "application/json"}, timeout=timeout)
        cands = data.get("candidates") or []
        parts = (cands[0].get("content", {}).get("parts") if cands else []) or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if text.lower() in ('""', "''", "none", "(silence)", "[silence]", "silence"):
            text = ""
    elif provider in ("groq", "openai"):
        fields = {"model": model, "language": language, "temperature": "0"}
        data = _multipart_upload_bytes(
            spec["base_url"] + "/audio/transcriptions", api_key, fields, "file", "audio.wav", wav_bytes, timeout
        )
        text = str(data.get("text") or "").strip()
    else:
        raise RuntimeError(f"Unsupported cloud STT provider: {provider}")

    elapsed = round(time.perf_counter() - t0, 3)
    cost_usd = audio_cost_usd(provider, model, duration)
    return {
        "text": text, "duration_s": round(duration, 3), "latency_s": elapsed,
        "cost_usd": cost_usd, "cost_rm": cost_usd * MYR_PER_USD, "model_returned": model,
    }


def transcribe_audio(provider: str, model: str, wav_path: Path, language: str = "ms", timeout: int = 90) -> dict:
    return transcribe_wav_bytes(provider, model, wav_path.read_bytes(), _wav_duration(wav_path), language, timeout)
