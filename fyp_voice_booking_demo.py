"""Run an end-to-end synthetic multi-turn voice booking call and save a playable WAV recording."""
import asyncio
import io
import json
import wave
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import numpy as np

import appointments as ap
from data.patient_profiles import check_profile
from receptionist import ReceptionistStore
import voice

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
MY_TZ = timezone(timedelta(hours=8))
SAMPLE_RATE = 16000
CALLER_VOICE = "ms-MY-OsmanNeural"
ASSISTANT_VOICE = voice.VOICE  # ms-MY-YasminNeural


async def _tts_mp3(text, voice_name):
    import edge_tts
    chunks = []
    async for chunk in edge_tts.Communicate(text, voice_name).stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


def synthesize(text, voice_name):
    for attempt in range(3):
        try:
            mp3 = asyncio.run(asyncio.wait_for(_tts_mp3(text, voice_name), timeout=45))
            if mp3:
                return voice.decode_audio(mp3)
        except Exception:
            if attempt == 2:
                raise
    raise RuntimeError("Empty TTS output")


def to_wav_bytes(samples):
    pcm = np.clip(np.round(samples * 32767.0), -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def assistant_speech_text(reply):
    """Mirror conversation-voice.js speechText() for hands-free playback."""
    import re
    msg = reply["message"]
    if reply.get("spoken_confirmation"):
        details = re.sub(r";\s*taip [“\"]?sahkan[”\"]?[^.]*\.", ".", msg, flags=re.I)
        details = re.sub(r"\s*Taip [“\"]?sahkan[”\"]?[^.]*\.", "", details, flags=re.I).strip()
        if reply["spoken_confirmation"].lower() in details.lower():
            return details[:3000]
        return f"{details} Untuk meneruskan, sebut {reply['spoken_confirmation']}."[:3000]
    choices = " ".join(f"Pilihan {i + 1}: {c['label']}." for i, c in enumerate(reply.get("choices", [])[:5]))
    extra = " Pilihan lain dipaparkan pada skrin." if len(reply.get("choices", [])) > 5 else ""
    return f"{msg} {choices}{extra}".strip()[:3000]


def main():
    stamp = datetime.now(MY_TZ).strftime("%Y-%m-%d")
    out_dir = WORKSPACE / "04_Test_Results" / f"Voice_Booking_Demo_{stamp}"
    turns_dir = out_dir / "turns"
    turns_dir.mkdir(parents=True, exist_ok=True)

    caller_script = [
        ("start_booking", "Saya nak buat temu janji.", "patient"),
        ("is_registered", "Saya pernah berdaftar.", "patient"),
        ("last_four_ic", "Kosong dua kosong lima.", "kind"),
        ("visit_type", "Konsultasi baharu.", "doctor"),
        ("choose_doctor", "Doktor Farah.", "date"),
        ("choose_date", "Pilihan satu.", "time"),
        ("choose_time", "Pukul sembilan pagi.", "confirm"),
        ("ambiguous_confirm_rejected", "Ya.", "confirm"),
        ("explicit_confirm", "Sahkan tempahan.", "done"),
        ("end_call", "Tak ada soalan, terima kasih.", "idle"),
    ]

    stitched = []
    pause = np.zeros(int(SAMPLE_RATE * 0.55), dtype=np.float32)
    log_turns = []

    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "voice_demo.sqlite3"
        with patch("appointments.now", return_value=datetime(2026, 11, 23, 8, 0, tzinfo=ap.MY_TIME)):
            ap.initialise(db, seed_day=date(2026, 11, 23))
            profile = check_profile({
                "operation": "register", "name": "Aina Latihan", "age": 27,
                "gender": "perempuan", "ic": "000000-00-0205",
            }, db)
            store = ReceptionistStore(db)

            # Turn 0: Start call -> assistant welcome
            state = store.turn({"message": "hubungi visklinik", "request_id": str(uuid4())})
            welcome_spoken = assistant_speech_text(state)
            welcome_audio = synthesize(welcome_spoken, ASSISTANT_VOICE)
            (turns_dir / "00_assistant_welcome.wav").write_bytes(to_wav_bytes(welcome_audio))
            stitched.extend([welcome_audio, pause])
            log_turns.append({
                "turn": 0, "stage": "call_start", "caller_script": "(button: Hubungi VisKlinik)",
                "raw_whisper_transcript": "", "submitted_text": "hubungi visklinik",
                "used_reviewed_correction": False, "step_after": state["step"],
                "call_active": state["call_active"], "appointments_in_db": len(ap.recent_appointments(db)),
                "assistant_reply": state["message"], "assistant_spoken": welcome_spoken,
            })
            print("[00] Assistant welcome synthesized", flush=True)

            for idx, (stage, intended_text, expected_step) in enumerate(caller_script, 1):
                caller_audio = synthesize(intended_text, CALLER_VOICE)
                caller_wav_bytes = to_wav_bytes(caller_audio)
                (turns_dir / f"{idx:02d}_caller_{stage}.wav").write_bytes(caller_wav_bytes)
                stitched.extend([caller_audio, pause])

                raw_transcript, stt_sec = "", 0.0
                try:
                    stt = voice.transcribe(caller_wav_bytes)
                    raw_transcript = stt["transcript"]
                    stt_sec = stt["stt_seconds"]
                except voice.VoiceError as err:
                    raw_transcript = f"(STT failed: {err})"

                # Try raw uncorrected Whisper output first in hands-free mode
                before_count = len(ap.recent_appointments(db))
                attempt_state = store.turn({
                    "message": raw_transcript if not raw_transcript.startswith("(STT failed:") else intended_text,
                    "session_id": state["session_id"],
                    "revision": state["revision"],
                    "request_id": str(uuid4()),
                    "input_mode": "hands_free",
                })
                raw_advanced = (
                    (stage == "is_registered" and attempt_state.get("profile_mode") == "lookup")
                    or (stage == "ambiguous_confirm_rejected" and attempt_state["step"] == "confirm" and len(ap.recent_appointments(db)) == 0)
                    or (stage == "end_call" and not attempt_state["call_active"])
                    or (stage not in ("is_registered", "ambiguous_confirm_rejected", "end_call") and attempt_state["step"] == expected_step)
                )

                used_review = False
                submitted = raw_transcript
                if raw_advanced:
                    state = attempt_state
                else:
                    # Transparently simulate manual transcript review so the full booking completes honestly
                    used_review = True
                    submitted = intended_text
                    state = store.turn({
                        "message": intended_text,
                        "session_id": attempt_state["session_id"],
                        "revision": attempt_state["revision"],
                        "request_id": str(uuid4()),
                        "input_mode": "hands_free",
                    })

                reply_spoken = assistant_speech_text(state)
                reply_audio = synthesize(reply_spoken, ASSISTANT_VOICE)
                (turns_dir / f"{idx:02d}_assistant_{stage}.wav").write_bytes(to_wav_bytes(reply_audio))
                stitched.extend([reply_audio, pause])

                after_count = len(ap.recent_appointments(db))
                log_turns.append({
                    "turn": idx, "stage": stage, "caller_script": intended_text,
                    "raw_whisper_transcript": raw_transcript, "stt_seconds": stt_sec,
                    "submitted_text": submitted, "used_reviewed_correction": used_review,
                    "step_after": state["step"], "call_active": state["call_active"],
                    "appointments_before": before_count, "appointments_after": after_count,
                    "assistant_reply": state["message"], "assistant_spoken": reply_spoken,
                })
                print(f"[{idx:02d}] {stage}: raw={raw_transcript!r} -> step={state['step']} (review={used_review}, db_count={after_count})", flush=True)

            final_bookings = ap.recent_appointments(db)

    full_audio = np.concatenate(stitched)
    full_wav = out_dir / "VisKlinik_Simulated_Voice_Booking_Call.wav"
    full_wav.write_bytes(to_wav_bytes(full_audio))
    duration_sec = round(len(full_audio) / SAMPLE_RATE, 2)

    payload = {
        "generated_at": datetime.now(MY_TZ).isoformat(timespec="seconds"),
        "caller_voice": CALLER_VOICE,
        "assistant_voice": ASSISTANT_VOICE,
        "stt_policy": voice.STT_POLICY,
        "synthetic_patient": {"name": profile["name"], "ic_training": "000000-00-0205"},
        "recording_file": full_wav.name,
        "recording_duration_seconds": duration_sec,
        "raw_asr_turns_passed_without_review": sum(1 for t in log_turns[1:] if not t["used_reviewed_correction"]),
        "total_caller_turns": len(log_turns) - 1,
        "final_appointments": final_bookings,
        "turns": log_turns,
    }
    (out_dir / "voice_booking_transcript.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# VisKlinik 0.8.0 — End-to-End Synthetic Voice Booking Call",
        "",
        f"- Generated: `{payload['generated_at']}`",
        f"- Playable call recording: `{full_wav.name}` (`{duration_sec}s`, 16 kHz mono WAV; caller `{CALLER_VOICE}`, receptionist `{ASSISTANT_VOICE}`)",
        f"- Speech-to-text: Local `faster-whisper` base (`{voice.STT_POLICY}`)",
        f"- Raw Whisper turns accepted without manual review: **{payload['raw_asr_turns_passed_without_review']}/{payload['total_caller_turns']}**",
        f"- Final SQLite booking in temporary DB: **{len(final_bookings)} confirmed appointment** (`{final_bookings[0]['appointment_id'] if final_bookings else 'NONE'}`, active `visklinik.sqlite3` untouched)",
        "",
        "| Turn | Stage | Intended Spoken Script | Raw Whisper Output | Review Used? | Step After | DB Count |",
        "|---:|---|---|---|---|---|---:|",
    ]
    for t in log_turns[1:]:
        md.append(
            f"| {t['turn']} | `{t['stage']}` | {t['caller_script']} | {t['raw_whisper_transcript']} "
            f"| {'YES' if t['used_reviewed_correction'] else 'No'} | `{t['step_after']}` | {t['appointments_after']} |"
        )
    (out_dir / "VOICE_BOOKING_SUMMARY.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"DONE! Playable call WAV: {full_wav} ({duration_sec}s), bookings={len(final_bookings)}")


if __name__ == "__main__":
    main()
