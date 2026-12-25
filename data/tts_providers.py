"""Unified TTS synthesis providers (Edge TTS, Gemini TTS, OpenAI TTS) with WAV/MP3 output."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import time
import wave
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from data.cloud_credentials import MYR_PER_USD, PROVIDERS, get_api_key

# Reference pricing (USD per 1M tokens / chars, Nov 2026)
# Gemini TTS audio output: ~$10/1M (flash-lite-tts), ~$20/1M (flash-tts); input text ~$0.10-$0.30/1M
# OpenAI gpt-4o-mini-tts: ~$12/1M audio tokens (~$0.015/min)
TTS_PRICING_USD_PER_M = {
    ("edge", "ms-MY-YasminNeural"): (0.0, 0.0),
    ("gemini", "gemini-3.8-flash-lite-tts"): (0.10, 10.0),
    ("gemini", "gemini-3.8-flash-tts"): (0.30, 20.0),
    ("openai", "gpt-4o-mini-tts"): (0.60, 12.0),
}


def _ensure_wav(raw: bytes, rate: int = 24000) -> bytes:
    if raw[:4] == b"RIFF":
        return raw
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(raw)
    return buf.getvalue()


def _audio_duration_seconds(raw: bytes, mime: str) -> float:
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw), "rb") as wf:
            return round(wf.getnframes() / float(wf.getframerate() or 24000), 3)
    try:
        import av  # noqa: PLC0415
        with av.open(io.BytesIO(raw)) as container:
            stream = container.streams.audio[0]
            if stream.duration and stream.time_base:
                return round(float(stream.duration * stream.time_base), 3)
            frames = sum(f.samples for f in container.decode(audio=0))
            return round(frames / float(stream.rate or 24000), 3)
    except Exception:
        # Rough MP3 48 kbps estimate fallback
        return round(len(raw) / 6000.0, 3)


def _audio_to_wav16k(raw: bytes) -> bytes:
    """Convert WAV or MP3 bytes to 16 kHz mono WAV for round-trip STT scoring."""
    import av  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    chunks = []
    with av.open(io.BytesIO(raw)) as container:
        resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(audio=0):
            for conv in resampler.resample(frame):
                chunks.append(conv.to_ndarray().flatten())
        for conv in resampler.resample(None):
            chunks.append(conv.to_ndarray().flatten())
    pcm = np.concatenate(chunks).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def synthesize_gemini_tts(model: str, text: str, voice_name: str = "Aoede", timeout: int = 35) -> dict:
    key = get_api_key("gemini")
    if not key:
        raise RuntimeError("Missing GEMINI_API_KEY in .env.local")
    url = f"{PROVIDERS['gemini']['native_base']}/models/{model}:generateContent?key={key}"
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
        },
    }
    t0 = time.perf_counter()
    req = Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    lat = round(time.perf_counter() - t0, 3)
    part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
    raw = _ensure_wav(base64.b64decode(part["data"]))
    usage = data.get("usageMetadata") or {}
    ptok = int(usage.get("promptTokenCount") or max(1, len(text) // 4))
    atok = int(usage.get("candidatesTokenCount") or 180)
    pin, pout = TTS_PRICING_USD_PER_M.get(("gemini", model), (0.10, 10.0))
    cost_usd = (ptok * pin + atok * pout) / 1_000_000.0
    return {
        "audio": raw, "mime": "audio/wav", "latency_s": lat,
        "duration_s": _audio_duration_seconds(raw, "audio/wav"),
        "cost_usd": cost_usd, "cost_rm": cost_usd * MYR_PER_USD,
    }


def synthesize_openai_tts(model: str, text: str, voice_name: str = "nova", timeout: int = 35) -> dict:
    key = get_api_key("openai")
    if not key:
        raise RuntimeError("Missing OPENAI_API_KEY in .env.local")
    payload = {
        "model": model, "voice": voice_name, "input": text,
        "instructions": "Speak warmly, clearly, and naturally in Malaysian Bahasa Melayu like a friendly clinic receptionist.",
        "response_format": "mp3", "speed": 1.05,
    }
    t0 = time.perf_counter()
    req = Request(
        PROVIDERS["openai"]["base_url"] + "/audio/speech",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    lat = round(time.perf_counter() - t0, 3)
    dur = _audio_duration_seconds(raw, "audio/mpeg")
    # OpenAI gpt-4o-mini-tts reference ~$0.015 per minute of audio
    cost_usd = (dur / 60.0) * 0.015
    return {
        "audio": raw, "mime": "audio/mpeg", "latency_s": lat,
        "duration_s": dur, "cost_usd": cost_usd, "cost_rm": cost_usd * MYR_PER_USD,
    }


def synthesize_edge_tts(text: str, voice_name: str = "ms-MY-YasminNeural", rate: str = "+8%", timeout: int = 40) -> dict:
    import edge_tts  # noqa: PLC0415

    async def _run() -> bytes:
        chunks = []
        async for chunk in edge_tts.Communicate(text, voice_name, rate=rate).stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        return b"".join(chunks)

    t0 = time.perf_counter()
    raw = asyncio.run(asyncio.wait_for(_run(), timeout=timeout))
    lat = round(time.perf_counter() - t0, 3)
    return {
        "audio": raw, "mime": "audio/mpeg", "latency_s": lat,
        "duration_s": _audio_duration_seconds(raw, "audio/mpeg"),
        "cost_usd": 0.0, "cost_rm": 0.0,
    }


def synthesize(provider: str, model: str, text: str) -> dict:
    try:
        if provider == "gemini":
            return synthesize_gemini_tts(model, text)
        if provider == "openai":
            return synthesize_openai_tts(model, text)
        if provider == "edge":
            return synthesize_edge_tts(text, voice_name=model)
        raise RuntimeError(f"Unsupported TTS provider: {provider}")
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:200]
        raise RuntimeError(f"HTTP {exc.code} from {provider}/{model}: {body}") from exc
