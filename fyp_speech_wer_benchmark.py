"""Generate 60 synthetic Malay/code-mixed WAV clips (30 clean + 30 noisy) and compute Whisper WER."""
import argparse
import asyncio
import csv
import io
import json
import re
import unicodedata
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

import intent_taxonomy as tx
import scenario
import voice

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
SCRIPTS_PATH = WORKSPACE / "06_Datasets" / "speech_wer_scripts_30.json"
MY_TZ = timezone(timedelta(hours=8))
SAMPLE_RATE = 16000
NOISE_SEED = 20261122


def normalize_for_wer(text):
    """Consistent text normalization for WER: NFKC, lowercase, strip punctuation, split words."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = text.replace("-", " ")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip().split()


def align_wer(ref_words, hyp_words):
    """Exact word-level Levenshtein alignment returning (S, D, I, N)."""
    n, m = len(ref_words), len(hyp_words)
    # dp[i][j] = (cost, S, D, I)
    dp = [[(0, 0, 0, 0)] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = (i, 0, i, 0)
    for j in range(1, m + 1):
        dp[0][j] = (j, 0, 0, j)
    for i in range(1, n + 1):
        rw = ref_words[i - 1]
        for j in range(1, m + 1):
            hw = hyp_words[j - 1]
            c_sub, s_sub, d_sub, i_sub = dp[i - 1][j - 1]
            sub = (c_sub, s_sub, d_sub, i_sub) if rw == hw else (c_sub + 1, s_sub + 1, d_sub, i_sub)
            c_del, s_del, d_del, i_del = dp[i - 1][j]
            delete = (c_del + 1, s_del, d_del + 1, i_del)
            c_ins, s_ins, d_ins, i_ins = dp[i][j - 1]
            insert = (c_ins + 1, s_ins, d_ins, i_ins + 1)
            dp[i][j] = min(sub, delete, insert, key=lambda x: (x[0], x[1], x[2], x[3]))
    _, s, d, ins = dp[n][m]
    return s, d, ins, n


def samples_to_wav_bytes(samples):
    pcm = np.clip(np.round(samples * 32767.0), -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def add_gaussian_noise(samples, snr_db, seed):
    rng = np.random.default_rng(seed)
    sig_power = float(np.mean(samples ** 2))
    noise_power = sig_power / (10.0 ** (snr_db / 10.0))
    noise = rng.normal(0.0, np.sqrt(noise_power), size=samples.shape).astype(np.float32)
    return np.clip(samples + noise, -1.0, 1.0)


async def _tts_mp3(text, voice_name):
    import edge_tts
    chunks = []
    async for chunk in edge_tts.Communicate(text, voice_name).stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


def synthesize_clean(text, voice_name):
    for attempt in range(3):
        try:
            mp3 = asyncio.run(asyncio.wait_for(_tts_mp3(text, voice_name), timeout=45))
            if mp3:
                return voice.decode_audio(mp3)
        except Exception:
            if attempt == 2:
                raise
    raise RuntimeError("Empty TTS output")


def summarize(rows, predicate):
    sub = [r for r in rows if predicate(r)]
    s = sum(r["substitutions"] for r in sub)
    d = sum(r["deletions"] for r in sub)
    ins = sum(r["insertions"] for r in sub)
    n = sum(r["ref_words"] for r in sub)
    wer = (s + d + ins) / n if n else 0.0
    failed = sum(1 for r in sub if r["asr_status"] != "ok")
    ref_ok = sum(1 for r in sub if r["ref_intent_correct"] == "YES")
    asr_ok = sum(1 for r in sub if r["asr_intent_correct"] == "YES")
    return {
        "files": len(sub), "failed": failed, "S": s, "D": d, "I": ins, "N": n,
        "wer": round(wer, 4), "ref_intent_ok": ref_ok, "asr_intent_ok": asr_ok,
    }


def main():
    parser = argparse.ArgumentParser(description="Run 60-file synthetic speech WER benchmark.")
    parser.add_argument("--snr-db", type=float, default=15.0)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    spec = json.loads(SCRIPTS_PATH.read_text(encoding="utf-8"))
    scripts = spec["scripts"]
    stamp = datetime.now(MY_TZ).strftime("%Y-%m-%d")
    out_dir = Path(args.out) if args.out else WORKSPACE / "04_Test_Results" / f"Speech_WER_Benchmark_{stamp}"
    clean_dir = out_dir / "audio" / "clean"
    noisy_dir = out_dir / "audio" / "noisy"
    clean_dir.mkdir(parents=True, exist_ok=True)
    noisy_dir.mkdir(parents=True, exist_ok=True)

    clinic_data = scenario.load()
    rows = []

    for idx, item in enumerate(scripts, 1):
        sid = item["script_id"]
        clean_wav = clean_dir / f"{sid}_clean.wav"
        noisy_wav = noisy_dir / f"{sid}_noisy_{int(args.snr_db)}db.wav"
        if clean_wav.is_file():
            clean_samples = voice.decode_audio(clean_wav.read_bytes())
        else:
            clean_samples = synthesize_clean(item["reference_text"], item["voice"])
            clean_wav.write_bytes(samples_to_wav_bytes(clean_samples))

        if not noisy_wav.is_file():
            noisy_samples = add_gaussian_noise(clean_samples, args.snr_db, NOISE_SEED + idx)
            noisy_wav.write_bytes(samples_to_wav_bytes(noisy_samples))

        ref_words = normalize_for_wer(item["reference_text"])
        ref_facets = scenario.facets(item["reference_text"], clinic_data)
        ref_pred = tx.rule_proposal_intent(item["reference_text"], facets=ref_facets)

        for condition, wav_path in (("clean", clean_wav), (f"noisy_{int(args.snr_db)}db", noisy_wav)):
            raw_bytes = wav_path.read_bytes()
            asr_status, hyp_text, audio_sec, stt_sec, err_msg = "ok", "", 0.0, 0.0, ""
            try:
                res = voice.transcribe(raw_bytes)
                hyp_text = res["transcript"]
                audio_sec = res["audio_seconds"]
                stt_sec = res["stt_seconds"]
            except voice.VoiceError as err:
                asr_status, err_msg = "failed", str(err)
            hyp_words = normalize_for_wer(hyp_text)
            s, d, ins, n = align_wer(ref_words, hyp_words)
            wer = round((s + d + ins) / n, 4) if n else 0.0
            asr_facets = scenario.facets(hyp_text, clinic_data) if hyp_text else []
            asr_pred = tx.rule_proposal_intent(hyp_text, facets=asr_facets) if hyp_text else "out_of_scope_inquiry"
            rows.append({
                "file_id": f"{sid}_{condition}", "script_id": sid, "condition": condition,
                "language_type": item["language_type"], "tts_voice": item["voice"],
                "expected_intent": item["expected_intent"],
                "reference_text": item["reference_text"], "raw_transcript": hyp_text,
                "asr_status": asr_status, "error_message": err_msg,
                "substitutions": s, "deletions": d, "insertions": ins, "ref_words": n,
                "wer": wer, "audio_seconds": audio_sec, "stt_seconds": stt_sec,
                "ref_predicted_intent": ref_pred,
                "ref_intent_correct": "YES" if ref_pred == item["expected_intent"] else "NO",
                "asr_predicted_intent": asr_pred,
                "asr_intent_correct": "YES" if asr_pred == item["expected_intent"] else "NO",
                "route_changed_by_asr": "YES" if asr_pred != ref_pred else "NO",
            })
        print(f"[{idx:02d}/{len(scripts)}] {sid} ({item['language_type']}, {item['voice']}) done", flush=True)

    with (out_dir / "speech_wer_results.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    groups = [
        ("Overall (all 60 files)", lambda r: True),
        ("Clean (30 files)", lambda r: r["condition"] == "clean"),
        (f"Noisy {int(args.snr_db)} dB (30 files)", lambda r: r["condition"] != "clean"),
        ("Bahasa Melayu (30 files)", lambda r: r["language_type"] == "Bahasa Melayu"),
        ("Code-mixed (30 files)", lambda r: r["language_type"] == "Code-mixed"),
        ("Clean — Bahasa Melayu (15)", lambda r: r["condition"] == "clean" and r["language_type"] == "Bahasa Melayu"),
        ("Clean — Code-mixed (15)", lambda r: r["condition"] == "clean" and r["language_type"] == "Code-mixed"),
        (f"Noisy {int(args.snr_db)} dB — Bahasa Melayu (15)", lambda r: r["condition"] != "clean" and r["language_type"] == "Bahasa Melayu"),
        (f"Noisy {int(args.snr_db)} dB — Code-mixed (15)", lambda r: r["condition"] != "clean" and r["language_type"] == "Code-mixed"),
        ("Voice: ms-MY-YasminNeural (30)", lambda r: r["tts_voice"] == "ms-MY-YasminNeural"),
        ("Voice: ms-MY-OsmanNeural (30)", lambda r: r["tts_voice"] == "ms-MY-OsmanNeural"),
    ]
    summary = {name: summarize(rows, pred) for name, pred in groups}

    manifest = {
        "generated_at": datetime.now(MY_TZ).isoformat(timespec="seconds"),
        "scripts_version": spec["version"],
        "tts_package_version": voice.tts_version(),
        "tts_voices": ["ms-MY-YasminNeural", "ms-MY-OsmanNeural"],
        "sample_rate_hz": SAMPLE_RATE,
        "noise_method": "white_gaussian_numpy_default_rng",
        "noise_snr_db": args.snr_db,
        "noise_seed_base": NOISE_SEED,
        "whisper_status": voice.status(),
        "normalization": "NFKC, lowercase, hyphen-to-space, strip punctuation, whitespace-split",
        "summary": summary,
    }
    (out_dir / "benchmark_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# VisKlinik 0.8.0 — Synthetic Speech WER Benchmark (60 Files)",
        "",
        f"- Generated: `{manifest['generated_at']}`",
        f"- Audio: 30 unique scripts (15 BM, 15 code-mixed) × 2 conditions (clean + {int(args.snr_db)} dB SNR Gaussian noise) = **60 mono 16 kHz WAV files**",
        f"- TTS: `edge-tts {manifest['tts_package_version']}` (`ms-MY-YasminNeural` 15 scripts + `ms-MY-OsmanNeural` 15 scripts)",
        f"- ASR: Local `Systran/faster-whisper-base` (`CPU int8`, `language='ms'`, policy `{voice.STT_POLICY}`)",
        "- Scope note: Synthetic TTS audio benchmark (no human speakers). Not a substitute for real-speaker evaluation.",
        "",
        "## Corpus WER & Paired 12-Class Intent Summary",
        "",
        "| Slice | Files | Failed | S | D | I | N | Corpus WER | Ref Intent | Raw ASR Intent |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, st in summary.items():
        md.append(
            f"| {name} | {st['files']} | {st['failed']} | {st['S']} | {st['D']} | {st['I']} | {st['N']} "
            f"| **{st['wer']*100:.2f}%** | {st['ref_intent_ok']}/{st['files']} | {st['asr_intent_ok']}/{st['files']} |"
        )

    changed = [r for r in rows if r["route_changed_by_asr"] == "YES"]
    md.extend(["", f"## Cases Where Raw ASR Changed Intent Route ({len(changed)}/60)", ""])
    if not changed:
        md.append("None.")
    else:
        md.extend(["| File ID | Language | Gold | Ref Pred | ASR Pred | Reference | Raw Whisper Transcript |", "|---|---|---|---|---|---|---|"])
        for r in changed:
            md.append(
                f"| {r['file_id']} | {r['language_type']} | `{r['expected_intent']}` | `{r['ref_predicted_intent']}` "
                f"| `{r['asr_predicted_intent']}` | {r['reference_text']} | {r['raw_transcript'] or '(empty/failed)'} |"
            )

    (out_dir / "SPEECH_WER_SUMMARY.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    ov = summary["Overall (all 60 files)"]
    print(f"DONE! Overall WER = {ov['wer']*100:.2f}% (S={ov['S']}, D={ov['D']}, I={ov['I']}, N={ov['N']}), Ref Intent={ov['ref_intent_ok']}/60, ASR Intent={ov['asr_intent_ok']}/60")
    print("Report:", out_dir / "SPEECH_WER_SUMMARY.md")


if __name__ == "__main__":
    main()
