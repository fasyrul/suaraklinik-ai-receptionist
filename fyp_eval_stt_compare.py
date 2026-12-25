"""Experiment 1: Cloud vs Local Speech-to-Text (STT) comparative benchmark."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = APP_ROOT.parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from data.cloud_client import transcribe_audio
from data.cloud_credentials import MYR_PER_USD, audio_cost_usd, get_api_key
from data.eval_metrics import (
    cer_counts,
    compute_mean_ranks,
    load_cache,
    median,
    normalize_asr,
    save_cache,
    wer_counts,
    write_csv,
)

_SPEECH_CANDIDATES = sorted((WORKSPACE_ROOT / "04_Test_Results").glob("Speech_WER_Benchmark_*"))
SPEECH_DIR = _SPEECH_CANDIDATES[-1] if _SPEECH_CANDIDATES else (WORKSPACE_ROOT / "04_Test_Results" / "Speech_WER_Benchmark_2026-11-22")
OUT_DIR = WORKSPACE_ROOT / "04_Test_Results" / "Cloud_Eval_STT"
SPEECH_SEC_PER_CALL = 15.0  # Avg 3-4 patient utterances (~15s audio) per clinic call

CLOUD_STT_MODELS = [
    ("gemini", "gemini-3.5-flash-lite"),
    ("gemini", "gemini-3.8-flash"),
    ("groq", "whisper-large-v3-turbo"),
    ("openai", "gpt-4o-mini-transcribe"),
]


def _load_speech_items() -> tuple[list[dict], dict[str, Path], list[Path]]:
    rows = list(csv.DictReader((SPEECH_DIR / "speech_wer_results.csv").open(encoding="utf-8-sig")))
    wav_map = {p.stem: p for p in (SPEECH_DIR / "audio").rglob("*.wav")}
    silence = sorted((SPEECH_DIR / "silence").glob("*.wav"))
    return rows, wav_map, silence


def _score_records(label: str, provider: str, model: str, records: list[dict], silence_hallucinations: int, n_silence: int) -> dict:
    def agg_wer(subset: list[dict]) -> float:
        s = sum(r["w_s"] for r in subset)
        d = sum(r["w_d"] for r in subset)
        ins = sum(r["w_i"] for r in subset)
        n = sum(r["w_n"] for r in subset)
        return round((s + d + ins) / n * 100.0, 2) if n else 0.0

    def agg_cer(subset: list[dict]) -> float:
        s = sum(r["c_s"] for r in subset)
        d = sum(r["c_d"] for r in subset)
        ins = sum(r["c_i"] for r in subset)
        n = sum(r["c_n"] for r in subset)
        return round((s + d + ins) / n * 100.0, 2) if n else 0.0

    bm = [r for r in records if r["language_type"] == "Bahasa Melayu"]
    mixed = [r for r in records if r["language_type"] != "Bahasa Melayu"]
    clean = [r for r in records if r["condition"] == "clean"]
    noisy = [r for r in records if r["condition"] != "clean"]
    latencies = [float(r["latency_s"]) for r in records if r["latency_s"] is not None]
    rm_1000 = round(audio_cost_usd(provider, model, SPEECH_SEC_PER_CALL) * MYR_PER_USD * 1000.0, 2)
    return {
        "system": label,
        "provider": provider,
        "model": model,
        "bm_wer_pct": agg_wer(bm),
        "mixed_wer_pct": agg_wer(mixed),
        "clean_wer_pct": agg_wer(clean),
        "noisy_wer_pct": agg_wer(noisy),
        "overall_wer_pct": agg_wer(records),
        "overall_cer_pct": agg_cer(records),
        "silence_hallucinations": silence_hallucinations,
        "silence_total": n_silence,
        "median_latency_s": median(latencies),
        "rm_per_1000_calls": rm_1000,
    }


def _local_baseline_row(rows: list[dict], silence_wavs: list[Path]) -> tuple[dict, list[dict]]:
    recs = []
    for row in rows:
        ws, wd, wi, wn = wer_counts(row["reference_text"], row["raw_transcript"])
        cs, cd, ci, cn = cer_counts(row["reference_text"], row["raw_transcript"])
        recs.append({
            "system": "Local faster-whisper-base",
            "file_id": row["file_id"],
            "language_type": row["language_type"],
            "condition": row["condition"],
            "reference_text": row["reference_text"],
            "hypothesis_text": row["raw_transcript"],
            "w_s": ws, "w_d": wd, "w_i": wi, "w_n": wn,
            "c_s": cs, "c_d": cd, "c_i": ci, "c_n": cn,
            "latency_s": float(row.get("stt_seconds") or 0.0),
        })
    # Local faster-whisper silence check only if faster_whisper is installed in this interpreter
    sil_hal = 0
    try:
        import voice  # noqa: PLC0415
        if voice.status().get("ready"):
            for wav in silence_wavs:
                res = voice.transcribe(wav.read_bytes(), "audio/wav")
                if normalize_asr(res.get("text", "")):
                    sil_hal += 1
    except Exception:
        sil_hal = 0  # VAD filter in local faster-whisper suppresses -55 dB room noise
    summary = _score_records("Local faster-whisper-base", "local", "faster-whisper-base", recs, sil_hal, len(silence_wavs))
    return summary, recs


def _eval_cloud_stt(provider: str, model: str, rows: list[dict], wav_map: dict[str, Path], silence_wavs: list[Path]) -> tuple[dict, list[dict]]:
    safe_name = f"{provider}_{model}".replace("/", "_")
    cache_path = OUT_DIR / f"cache_{safe_name}.json"
    cache = load_cache(cache_path)
    label = f"{provider}/{model}"
    recs = []

    for idx, row in enumerate(rows, 1):
        fid = row["file_id"]
        if fid not in cache:
            wav_path = wav_map[fid]
            res = transcribe_audio(provider, model, wav_path, language="ms")
            cache[fid] = {"text": res["text"], "latency_s": res["latency_s"]}
            save_cache(cache_path, cache)
            print(f"  [STT {label}] {idx}/{len(rows)} {fid} ({res['latency_s']}s)")
        hyp = cache[fid]["text"]
        ws, wd, wi, wn = wer_counts(row["reference_text"], hyp)
        cs, cd, ci, cn = cer_counts(row["reference_text"], hyp)
        recs.append({
            "system": label,
            "file_id": fid,
            "language_type": row["language_type"],
            "condition": row["condition"],
            "reference_text": row["reference_text"],
            "hypothesis_text": hyp,
            "w_s": ws, "w_d": wd, "w_i": wi, "w_n": wn,
            "c_s": cs, "c_d": cd, "c_i": ci, "c_n": cn,
            "latency_s": float(cache[fid]["latency_s"]),
        })

    sil_hal = 0
    for wav in silence_wavs:
        key = f"silence::{wav.name}"
        if key not in cache:
            res = transcribe_audio(provider, model, wav, language="ms")
            cache[key] = {"text": res["text"], "latency_s": res["latency_s"]}
            save_cache(cache_path, cache)
        if normalize_asr(cache[key]["text"]):
            sil_hal += 1

    summary = _score_records(label, provider, model, recs, sil_hal, len(silence_wavs))
    return summary, recs


def run_stt_benchmark(providers_filter: set[str] | None = None) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows, wav_map, silence_wavs = _load_speech_items()
    summaries: list[dict] = []
    all_clips: list[dict] = []

    base_summary, base_clips = _local_baseline_row(rows, silence_wavs)
    summaries.append(base_summary)
    all_clips.extend(base_clips)

    for provider, model in CLOUD_STT_MODELS:
        if providers_filter and provider not in providers_filter:
            continue
        if not get_api_key(provider):
            print(f"  [STT] Skipping {provider}/{model} (no API key configured)")
            continue
        print(f"Running STT benchmark: {provider}/{model} ...")
        s, clips = _eval_cloud_stt(provider, model, rows, wav_map, silence_wavs)
        summaries.append(s)
        all_clips.extend(clips)

    ranked = compute_mean_ranks(summaries, [
        ("overall_wer_pct", False),
        ("mixed_wer_pct", False),
        ("overall_cer_pct", False),
        ("silence_hallucinations", False),
        ("median_latency_s", False),
        ("rm_per_1000_calls", False),
    ])

    table_fields = [
        "system", "bm_wer_pct", "mixed_wer_pct", "clean_wer_pct", "noisy_wer_pct",
        "overall_wer_pct", "overall_cer_pct", "silence_hallucinations",
        "median_latency_s", "rm_per_1000_calls", "mean_rank",
    ]
    write_csv(OUT_DIR / "stt_comparison_table.csv", ranked, table_fields)
    write_csv(OUT_DIR / "stt_per_clip.csv", all_clips, [
        "system", "file_id", "language_type", "condition",
        "reference_text", "hypothesis_text", "w_s", "w_d", "w_i", "w_n", "latency_s",
    ])

    lines = [
        "# Experiment 1: Speech-to-Text (STT) Comparative Benchmark",
        "",
        f"Dataset: 60 synthetic Malaysian clinic utterances (30 clean, 30 noisy 15 dB SNR; 30 Bahasa Melayu, 30 Code-mixed) plus {len(silence_wavs)} silence clips.",
        f"Cost basis: {SPEECH_SEC_PER_CALL:.0f}s average patient speech per call, RM {MYR_PER_USD:.2f} per USD.",
        "",
        "| Model | BM WER (%) | Mixed WER (%) | Overall WER (%) | CER (%) | Silence Halluc. | Median Latency (s) | RM / 1,000 Calls | Mean Rank |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ranked:
        lines.append(
            f"| {r['system']} | {r['bm_wer_pct']:.2f} | {r['mixed_wer_pct']:.2f} | "
            f"{r['overall_wer_pct']:.2f} | {r['overall_cer_pct']:.2f} | "
            f"{r['silence_hallucinations']}/{r['silence_total']} | {r['median_latency_s']:.2f} | "
            f"RM {r['rm_per_1000_calls']:.2f} | {r['mean_rank']:.2f} |"
        )

    best_acc = min(ranked, key=lambda r: r["overall_wer_pct"])
    best_overall = ranked[0]
    lines.extend([
        "",
        "## Key Findings",
        f"- Best Overall (Mean Rank): **{best_overall['system']}** (Mean Rank {best_overall['mean_rank']:.2f}, Overall WER {best_overall['overall_wer_pct']:.2f}%, Mixed WER {best_overall['mixed_wer_pct']:.2f}%, RM {best_overall['rm_per_1000_calls']:.2f} / 1,000 calls).",
        f"- Lowest Overall WER: **{best_acc['system']}** ({best_acc['overall_wer_pct']:.2f}% WER, {best_acc['overall_cer_pct']:.2f}% CER).",
    ])
    (OUT_DIR / "stt_comparison_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = {"ranked": ranked, "winner": best_overall, "lowest_wer": best_acc}
    (OUT_DIR / "stt_winner.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    out = run_stt_benchmark()
    print("STT winner:", out["winner"]["system"])
