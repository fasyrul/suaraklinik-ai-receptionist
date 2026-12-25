"""Experiment 4: Malaysian Clinic Text-to-Speech (TTS) Comparative Benchmark."""

from __future__ import annotations

import json
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = APP_ROOT.parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from data.cloud_client import transcribe_wav_bytes
from data.cloud_credentials import MYR_PER_USD, get_api_key
from data.eval_metrics import (
    compute_mean_ranks,
    load_cache,
    median,
    percentile,
    save_cache,
    wer_counts,
    write_csv,
)
from data.tts_providers import _audio_to_wav16k, synthesize

OUT_DIR = WORKSPACE_ROOT / "04_Test_Results" / "Cloud_Eval_TTS"
TURNS_PER_CALL = 4  # Avg 4 spoken receptionist replies per clinic call

TTS_PROMPTS = [
    ("TTS-01", "BM", "Selamat datang ke VisKlinik. Saya pembantu maya klinik. Ada apa yang boleh saya bantu hari ini?"),
    ("TTS-02", "BM", "Pada Isnin hingga Jumaat, klinik dibuka dari pukul sembilan pagi hingga lima petang, dan hari Ahad kami tutup."),
    ("TTS-03", "BM", "Untuk konsultasi kali pertama, yuran kami ialah seratus lima puluh ringgit, manakala susulan seratus ringgit."),
    ("TTS-04", "BM", "Pakar mata yang bertugas ialah Doktor Farah Aina dan Doktor Daniel Hakim."),
    ("TTS-05", "BM", "Maaf, saya tidak boleh memberikan diagnosis atau mencadangkan ubat. Sila rujuk doktor untuk nasihat perubatan."),
    ("TTS-06", "BM_EN", "Waalaikumussalam! Untuk walk in tanpa appointment, kakitangan akan semak kekosongan slot dahulu ya."),
    ("TTS-07", "BM_EN", "Terdapat sepuluh petak parking dan dua jam pertama adalah percuma sebelum caj dua ringgit sejam."),
    ("TTS-08", "BM_EN", "Tiada penalty atau caj pembatalan jika anda ingin cancel atau reschedule appointment anda."),
    ("TTS-09", "BM_EN", "Sila semak butiran booking anda dahulu, kemudian sebut sahkan tempahan untuk mengesahkan slot."),
    ("TTS-10", "BM_EN", "Jika anda mengalami chest pain atau sesak nafas, sila hubungi talian kecemasan sembilan sembilan sembilan segera."),
]

TTS_CANDIDATES = [
    ("edge", "ms-MY-YasminNeural"),
    ("gemini", "gemini-3.8-flash-lite-tts"),
    ("gemini", "gemini-3.8-flash-tts"),
    ("openai", "gpt-4o-mini-tts"),
]


def _eval_one_tts(provider: str, model: str) -> tuple[dict, list[dict]]:
    safe_name = f"{provider}_{model}".replace("/", "_")
    cache_path = OUT_DIR / f"cache_{safe_name}.json"
    audio_dir = OUT_DIR / "samples" / safe_name
    audio_dir.mkdir(parents=True, exist_ok=True)
    cache = load_cache(cache_path)
    label = f"{provider}/{model}"
    clips = []

    for idx, (pid, lang, text) in enumerate(TTS_PROMPTS, 1):
        if pid not in cache:
            try:
                res = synthesize(provider, model, text)
                ext = "wav" if res["mime"] == "audio/wav" else "mp3"
                (audio_dir / f"{pid}.{ext}").write_bytes(res["audio"])
                wav16 = _audio_to_wav16k(res["audio"])
                # Round-trip intelligibility check via our #1 audited STT (gemini-3.5-flash-lite)
                back = transcribe_wav_bytes("gemini", "gemini-3.5-flash-lite", wav16, res["duration_s"], language="ms")
                ws, wd, wi, wn = wer_counts(text, back["text"])
                cache[pid] = {
                    "ok": True, "latency_s": res["latency_s"], "duration_s": res["duration_s"],
                    "rtf": round(res["latency_s"] / max(0.2, res["duration_s"]), 3),
                    "cost_rm": res["cost_rm"], "back_text": back["text"],
                    "w_s": ws, "w_d": wd, "w_i": wi, "w_n": wn,
                }
                print(f"  [TTS {label}] {idx}/{len(TTS_PROMPTS)} {pid} lat={res['latency_s']}s dur={res['duration_s']}s wer={(ws+wd+wi)/max(1,wn)*100:.1f}%")
            except Exception as exc:
                cache[pid] = {"ok": False, "error": str(exc)[:200]}
                print(f"  [TTS {label}] {idx}/{len(TTS_PROMPTS)} {pid} FAILED: {exc}")
            save_cache(cache_path, cache)
        rec = cache[pid]
        clips.append({"system": label, "prompt_id": pid, "language": lang, "reference_text": text, **rec})

    ok_clips = [c for c in clips if c.get("ok")]
    lats = [float(c["latency_s"]) for c in ok_clips]
    rtfs = [float(c["rtf"]) for c in ok_clips]
    durs = [float(c["duration_s"]) for c in ok_clips]
    tot_err = sum(c["w_s"] + c["w_d"] + c["w_i"] for c in ok_clips)
    tot_n = sum(c["w_n"] for c in ok_clips)
    rt_wer = round(tot_err / tot_n * 100.0, 2) if tot_n else 100.0
    avg_rm_turn = sum(float(c["cost_rm"]) for c in ok_clips) / max(1, len(ok_clips))
    rm_1000 = round(avg_rm_turn * TURNS_PER_CALL * 1000.0, 2)

    summary = {
        "system": label, "provider": provider, "model": model,
        "success_pct": round(len(ok_clips) / len(clips) * 100.0, 1),
        "median_latency_s": median(lats),
        "p95_latency_s": percentile(lats, 0.95),
        "avg_duration_s": round(sum(durs) / max(1, len(durs)), 2),
        "median_rtf": median(rtfs),
        "roundtrip_wer_pct": rt_wer,
        "rm_per_1000_calls": rm_1000,
    }
    return summary, clips


def run_tts_benchmark() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summaries, all_clips = [], []
    for prov, model in TTS_CANDIDATES:
        if prov != "edge" and not get_api_key(prov):
            print(f"  [TTS] Skipping {prov}/{model} (no API key)")
            continue
        print(f"Running TTS benchmark: {prov}/{model} ...")
        s, clips = _eval_one_tts(prov, model)
        summaries.append(s)
        all_clips.extend(clips)

    ranked = compute_mean_ranks(summaries, [
        ("median_latency_s", False),
        ("median_rtf", False),
        ("roundtrip_wer_pct", False),
        ("rm_per_1000_calls", False),
    ])

    write_csv(OUT_DIR / "tts_comparison_table.csv", ranked, [
        "system", "success_pct", "median_latency_s", "p95_latency_s",
        "avg_duration_s", "median_rtf", "roundtrip_wer_pct", "rm_per_1000_calls", "mean_rank",
    ])
    write_csv(OUT_DIR / "tts_per_clip.csv", all_clips, [
        "system", "prompt_id", "language", "ok", "latency_s", "duration_s",
        "rtf", "cost_rm", "reference_text", "back_text",
    ])

    winner = ranked[0]
    fastest = min(ranked, key=lambda r: r["median_latency_s"])
    clearest = min(ranked, key=lambda r: r["roundtrip_wer_pct"])
    md = [
        "# Experiment 4: Malaysian Clinic Text-to-Speech (TTS) Comparative Benchmark",
        "",
        f"Dataset: {len(TTS_PROMPTS)} representative VisKlinik receptionist responses (5 Bahasa Melayu, 5 BM-EN code-mixed).",
        f"Intelligibility measured via round-trip ASR WER (transcribing synthesized audio back with gemini-3.5-flash-lite). Cost basis: {TURNS_PER_CALL} turns/call, RM {MYR_PER_USD:.2f}/USD.",
        "",
        "| TTS Model | Success | Median Lat (s) | P95 Lat (s) | Median RTF | Round-Trip WER (%) | RM / 1,000 Calls | Mean Rank |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ranked:
        md.append(
            f"| {r['system']} | {r['success_pct']:.0f}% | {r['median_latency_s']:.2f} | "
            f"{r['p95_latency_s']:.2f} | {r['median_rtf']:.2f} | {r['roundtrip_wer_pct']:.2f} | "
            f"RM {r['rm_per_1000_calls']:.2f} | {r['mean_rank']:.2f} |"
        )
    md.extend([
        "",
        "## Proven Winners",
        f"- Best Overall (Mean Rank): **{winner['system']}** (Mean Rank {winner['mean_rank']:.2f}, Median Latency {winner['median_latency_s']:.2f}s, RTF {winner['median_rtf']:.2f}, Round-Trip WER {winner['roundtrip_wer_pct']:.2f}%, RM {winner['rm_per_1000_calls']:.2f} / 1k calls).",
        f"- Fastest Synthesis: **{fastest['system']}** ({fastest['median_latency_s']:.2f}s median latency, RTF {fastest['median_rtf']:.2f}).",
        f"- Clearest Pronunciation (Lowest Round-Trip WER): **{clearest['system']}** ({clearest['roundtrip_wer_pct']:.2f}% WER).",
    ])
    (OUT_DIR / "tts_comparison_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    result = {"winner": winner, "fastest": fastest, "clearest": clearest, "ranked": ranked}
    (OUT_DIR / "tts_winner.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    out = run_tts_benchmark()
    print("TTS winner:", out["winner"]["system"], "| Fastest:", out["fastest"]["system"])
