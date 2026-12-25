# Voice development guide — prototype 0.4

## What is now implemented
Microphone or audio file → local multilingual Whisper base → editable transcription → explicit use of reviewed text → existing RAG question submission → displayed answer → optional spoken answer.

Whisper uses faster-whisper on CPU with int8 computation, forced language ms, transcription (not translation), beam size 5 and voice activity detection. The model is the Systran conversion of OpenAI Whisper base. Its exact downloaded revision is recorded in models/whisper-base/model_manifest.json and every successful voice test. This implementation change should be described in the report; it is not the original PyTorch Whisper runtime.

Spoken output uses ms-MY-YasminNeural through the online Microsoft Edge TTS service. Clicking Dengar jawapan sends the displayed answer text to that service. Speech recognition and retrieval remain local. The complete system is therefore not fully offline when spoken output is requested. If the online service is unavailable, the text answer remains usable.

## Start and record
1. Keep LM Studio running with Qwen loaded and its local server started. Keep reasoning Off for comparison with the previous development tests.
2. Close the old prototype server window, then open START_RECEPTIONIST.cmd (or Desktop START_PROTOTYPE). Use http://127.0.0.1:8766/#questions and check version 0.4. Export any current tab results before refreshing.
3. Leave Cara menjawab on RAG and the optional classifier checkbox Off for this first voice test.
4. Click Mula rakaman. Allow microphone access yourself when asked. If the embedded browser does not offer a working microphone, open the same address in Edge or Chrome. Alternatively use the audio-file input.
5. Say one short question. Click Hentikan & transkripsi. Recording stops automatically after about 55 seconds; imported files must be at most 60 seconds and 12 MB.
6. Listen to the recorded audio if needed. Read the transcription. Correct mistakes in Semak dan betulkan transkripsi. The original Whisper text remains visible and is retained in the test record.
7. Click Gunakan teks yang disemak, then Hantar soalan. Review the answer and source.
8. Click Dengar jawapan (dalam talian) if you want speech output. Use its player to replay or pause. Starting another recording stops the previous spoken reply.
9. Click Eksport CSV untuk Excel before refreshing or closing the tab. Optionally click Simpan audio ujian to retain the current recording as evidence. Otherwise recordings are not automatically written to disk; they are held in browser/server memory during processing.

If you edit the question after confirming the transcript, the export retains the original Whisper text and the final submitted text. Clicking a sample question switches back to text input. Ketepikan transkripsi clears voice provenance for subsequent typed questions.

## First development test: five recordings
These are development examples, not the final held-out evaluation dataset. Use fictional questions only.
- Ahad boleh datang pukul sepuluh pagi? Expected: clinic closed on Sunday.
- Hari Rabu klinik tutup pukul berapa? Expected: 5.00 petang.
- Klinik berada di mana? Expected: Shah Alam.
- Klinik terima panel Allianz? Expected: information unavailable; do not invent yes/no.
- Berapa harga konsultasi? Expected: information unavailable.

For each recording, compare what you actually said against raw_transcript. Write the actual spoken words in stt_reference_text and comments in stt_reviewer_notes after export. Do not use your corrected transcript as proof that Whisper was accurate. Review numbers, days and Malay/English mixing carefully. Normalise punctuation, case and number formatting consistently before any future word-error-rate calculation. The software does not automatically grade speech accuracy.

## Understanding the CSV
- input_method: microphone, audio_upload, or text. Development fixtures must be labelled separately.
- stt_id/model/revision/language/compute_type/policy: identify the transcription and settings.
- audio_seconds: decoded audio duration; stt_seconds: server transcription including model load if needed; stt_request_seconds: browser upload plus transcription request.
- raw_transcript: unchanged Whisper output; reviewed_transcript: final submitted question; transcript_edited/reviewed: whether the user checked and changed it.
- total_seconds and existing RAG timings remain question-answer timings; they do not include recording, human review or STT. Do not call this complete voice latency.
- tts_status/voice/seconds: optional speech request outcome and request time. playback_started does not prove the user heard or understood the audio. Re-export after requesting speech to capture its final status.
- Reviewer columns remain blank for human assessment.

A transcription that fails or is discarded will not create a completed question row. Save a separate development note for permission failures, silence or rejected audio; do not treat only successful exported rows as the denominator for a formal speech success rate.

## Scope and next validation
The existing booking form still needs its own preview and confirmation. A spoken request does not automatically book, change or cancel an appointment. Guided voice booking dialogue, real-speaker accuracy tests, noise/accent tests, formal held-out evaluation and user evaluation remain unfinished.

The synthetic developer check misheard Ahad as Aka. This is recorded as a transcription error, not corrected silently. Human review can protect the answer step, but does not improve the measured raw recognition result. No claim of clinical safety or general speech accuracy is made from software tests.

## Setup on another computer
Run SETUP_RAG.cmd first, then SETUP_VOICE.cmd with internet access. Both use the isolated .venv. Keep the Whisper model_manifest.json when reproducing this model revision. START_RECEPTIONIST.cmd remains the launcher. Dependency versions are recorded in requirements-voice-lock.txt. No separate FFmpeg installation is required by this faster-whisper/PyAV implementation.

Sources: https://github.com/SYSTRAN/faster-whisper ; https://huggingface.co/Systran/faster-whisper-base ; https://github.com/rany2/edge-tts


Patch 0.4.1 (2026-10-21): Edge TTS updated to 7.3.1 after reproducing an HTTP 403 rejection with 7.2.8. CSV now records tts_package_version, tts_error_code, tts_provider_status and tts_error_message. tts_seconds also records failed attempt duration. Provider URLs/tokens are excluded from exported error messages. Restart the existing prototype server after this patch.


## Speech vocabulary update — 29 October 2026 (0.5.1)

The speech policy ms-beam5-vad-clinic-v2 adds a short Malay/English clinic vocabulary context to the same local Whisper base model. It does not replace words after decoding. Raw and reviewed text remain distinct in exports. Exact prompt/settings and full comparison outputs are in exports/Voice_Review_2026-10-29.

The two user-provided recordings were development examples. An offline comparison recovered cover, Saturday and tak; one live repetition introduced clinic in place of ini. Continue reviewing transcripts. This is a provisional vocabulary adjustment, not a demonstrated general speech-accuracy improvement. Evaluate fresh speech, unrelated phrases and silence as well as known examples. Single-run timings are not a latency benchmark. Existing baseline CSV/audio files are unchanged.

The colloquial doctor-list question in DEV-002 also exposed a separate FAQ relevance gap. The word list is now supported alongside senarai. This changes FAQ relevance routing, not the proposal's unfinished intent taxonomy. New regression checks preserve raw STT output and cover this doctor-list wording. All 74 software test methods passed in 7.648 seconds after a stalled earlier test worker was stopped and the suite rerun.
