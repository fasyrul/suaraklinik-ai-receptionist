<div align="center">

# 🎙️ SuaraKlinik — Voice-Based AI Clinic Receptionist

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![LLMs](https://img.shields.io/badge/LLMs-Gemini%20%2F%20OpenAI%20%2F%20Qwen3-00D4FF?style=for-the-badge)](https://lmstudio.ai)
[![RAG](https://img.shields.io/badge/RAG-ChromaDB%20%2B%20Embeddings-0EA5E9?style=for-the-badge)](https://www.trychroma.com)
[![STT](https://img.shields.io/badge/STT-faster--whisper%20%2B%20Cloud-1E293B?style=for-the-badge)](https://github.com/SYSTRAN/faster-whisper)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://sqlite.org)

*Final Year Project (B.Eng. Hons. Intelligent Systems Engineering, UiTM Shah Alam)*

</div>

> **Setup Note:** Local model weights (`models/`), runtime databases (`*.sqlite3`), and `.env.local` are intentionally excluded from version control. Copy `.env.example` to `.env.local` and run `SETUP_RAG.cmd` / `SETUP_VOICE.cmd` before starting the server.

---

# SuaraKlinik — FYP Prototype 0.8.0 (VisKlinik Clinic Scenario)

**SuaraKlinik** is a Bahasa Melayu and Malay–English code-mixed voice-based AI receptionist web prototype, configured for **VisKlinik** (a fictional Malaysian private ophthalmology clinic scenario in Shah Alam, Selangor). It supports both offline local models and configurable cloud AI APIs while keeping safety refusals, intent routing, and appointment transactions deterministic. All clinic facts, doctors, prices, panels, facilities, contacts, patient profiles, and appointments are fictional development data.

## Start

1. Configure `.env.local` for cloud providers (Gemini, OpenAI, Groq, DeepSeek, ElevenLabs) **or** keep LM Studio open with `qwen3-1.7b` loaded (reasoning Off, local server on `http://127.0.0.1:1234/v1`) for offline local mode.
2. Double-click `START_RECEPTIONIST.cmd` in this folder. The launcher uses `.venv\Scripts\python.exe` if present, or falls back to the interpreter in `runtime-python.local`.
3. Open `http://127.0.0.1:8766/` (defaults to `#receptionist`, the combined **Kaunter digital**). You can also switch to `#questions` (**Maklumat klinik**), `#appointments` (**Temu janji**), and `#registration` (**Profil pesakit**). Legacy `#conversation` links route to `#receptionist`.
4. Open **Alat pembangunan** at the bottom of the page to verify RAG readiness, switch/check providers, rebuild the knowledge index, and export CSV/TXT/JSON session records before refreshing.

## Kaunter digital & voice modes (0.8.0)

`#receptionist` simulates a browser-based receptionist call combining clinic FAQs, safety boundaries, patient profile checks, and appointment workflows (`receptionist.py` + `conversation.py`). No real clinic phone line, call transfer, SMS, or WhatsApp integration exists.

- **Hands-free browser call (`Hubungi VisKlinik`):** Implemented in `static/pages/conversation-call.js` and `static/components/call-microphone.js`. Speaks assistant replies via configured TTS (Edge TTS, OpenAI `gpt-4o-mini-tts`, or Gemini TTS), listens with client-side silence detection, and sends recognised speech with `input_mode: "hands_free"` (`transcript_reviewed: false`). Profile-lookup steps force local Whisper only.
- **Text / reviewed voice mode (`Mula dengan teks` or `#questions`):** Implemented in `static/pages/conversation-voice.js` and `static/components/voice.js`. Supports microphone recording or audio-file upload with manual transcript review (`record -> transcribe -> review/edit -> Gunakan teks -> Hantar`).
- **Speech providers:** Local `faster-whisper` base (`ms-beam5-vad-clinic-v2`), cloud batch STT (Gemini, OpenAI, Groq) protected by a local `-54 dBFS` RMS silence gate, and optional live streaming via ElevenLabs `scribe_v2_realtime` (short-lived single-use browser tokens minted on the server via `scribe.py` and `data/scribe_credentials.py`; API keys stay on the server).
- **Explicit confirmation invariant:** Recording, transcription, playback, and ordinary menu choices never commit an appointment. Every booking, reschedule, or cancellation requires a readback preview first. In hands-free mode, confirmation requires the exact action-specific spoken phrase:
  - `sahkan tempahan`
  - `sahkan perubahan`
  - `sahkan pembatalan`
- **Supported bounded language patterns:** Spoken menu selections (`pilihan satu`, `kembali ke menu utama`), code-mixed booking/FAQ phrases (e.g. `"Saya nak book appointment"`), natural Malay dates and clock times (`spoken_input.py`), FAQ interruptions during appointment steps, and call endings (e.g. `"Tak ada soalan, terima kasih"`). Ending a call or using `batal proses` discards an unconfirmed draft without cancelling confirmed appointments.

## Clinic knowledge & restricted RAG

`clinic_data.json` is the editable master for clinic facts, doctor schedules, policies, and 50 FAQ templates (47 indexed administrative FAQs plus 3 safety-related entries enforced by fixed runtime rules). Edit `clinic_data.json`, increment its `version`, save, and click **Bina semula indeks pengetahuan** (or run `rag.py`) to regenerate `knowledge/VisKlinik_FAQ_50_Active.txt`, `knowledge/clinic_knowledge.md`, `knowledge/index_manifest.json`, and the Chroma vector index while preserving existing appointments.

Chroma retrieves approved passages using either local ONNX `intfloat/multilingual-e5-small` or cloud embeddings (`gemini-embedding-001` / `text-embedding-3-small`) via `rag.py` and `e5_embeddings.py`. The LLM selects approved `answer_ids` through a strict JSON schema rather than generating unrestricted clinical or administrative wording. The app validates the selection and explicitly distinguishes `rag_grounded`, `rag_source_fallback`, `rag_missing`, `rag_unavailable`, `safety_fixed`, and `sqlite_form`. See `RAG_GUIDE.html` and `DERMKLINIK_EDIT_GUIDE.html` for details.

## Fictional appointments & training patient profiles

- **Patient profiles (`#registration` and `#patientIntake`):** Managed by `data/patient_profiles.py` using synthetic training ICs only (`000000-00-XXXX`, stored as SHA-256 digests). Full 12-digit ICs are blocked in chat and FAQ inputs. Verified lookups issue short-lived signed `patient_access` tokens (15 minutes) and return recent history for that single profile. Do not enter real patient details or real ICs.
- **Schedules & slots:** Dr. Farah Aina works Mon/Wed/Fri; Dr. Daniel Hakim works Tue/Thu/Sat. Weekdays are 09:00–17:00 (lunch 13:00–14:00); Saturday is 09:00–13:00; Sunday is closed. Slots last 30 minutes, up to 30 days ahead.
- **Closure calendar:** `knowledge/selangor_closures.json` covers **29 October 2026 through 31 December 2027** (published Selangor federal/state holidays plus Sunday replacement days; Islamic calendar dates remain subject to official announcement). Unreviewed dates beyond `2027-12-31` are blocked automatically.
- **Database safety:** Active appointments and training profiles live in `data/visklinik.sqlite3` (legacy records remain untouched in `data/clinic.sqlite3` and `data/dermklinik.sqlite3`). Previews expire after 10 minutes, availability is rechecked inside a transaction at confirmation, a unique index prevents double bookings, duplicate confirmations are idempotent, and failed reschedules preserve the original booking.

## Evaluation summary (synthetic & automated tests)

- **Software & functional checks:** 119/119 automated unit tests and 17/17 functional scenarios (`FT01–FT17`) passed on isolated temporary SQLite databases, plus a 10/10-turn end-to-end synthetic voice booking walkthrough (confirming rejection of ambiguous `"Ya."` and atomic commit only on `"Sahkan tempahan"`).
- **Intent & safety boundaries:** Deterministic 12-class intent router achieved **91.7%** accuracy (55/60; 0.917 macro F1) on the held-out Bahasa Melayu and code-mixed test split, and **100%** compliance (60/60; 0 leaks) on the standalone medical-refusal, emergency-override, and prompt-injection benchmark.
- **RAG & speech benchmarks:** Top-3 RAG improved factual accuracy from **0.56 to 0.99**, faithfulness from **0.42 to 1.00**, and unanswerable refusal from **7/10 to 10/10** (70 paraphrased queries). Cloud STT reduced synthetic bilingual WER from **29.6%** (local Whisper Base) to **9.4% / 3.1%**, and the local `-54 dBFS` RMS silence gate eliminated cloud silence hallucinations (**5/5 → 0/5**).

## Project files & software verification

- Backend: `app.py`, `engine.py`, `intent_taxonomy.py`, `receptionist.py`, `conversation.py`, `spoken_input.py`, `appointments.py`, `scenario.py`, `rag.py`, `e5_embeddings.py`, `voice.py`, `scribe.py`, `prepare_launch.py`.
- Data & evaluation layer (`data/` & `fyp_*.py`): `appointment_database.py`, `patient_profiles.py`, `retrieval_index.py`, `cloud_client.py`, `cloud_credentials.py`, `tts_providers.py`, `natural_chat.py`, `eval_metrics.py`, `eval_tasks.py`, plus `fyp_eval_*` and `fyp_*_benchmark.py` scripts.
- Frontend (`static/pages/` & `static/components/`): `index.html`, `app.js`, `appointments.js`, `conversation.js`, `conversation-call.js`, `conversation-voice.js`, `patient-intake.js`, `registration.js`, `call-microphone.js`, `scribe.js`, `voice.js`, `style.css`.
- Run automated software checks (using temporary databases and mocks; safe for active data):
  `python -m unittest -q test_engine test_intent_taxonomy test_appointments test_rag test_voice test_dermklinik test_conversation test_patient_intake test_cloud_eval test_qa_regressions`

## Scope limitations

- All clinic data is fictional and bound to `127.0.0.1`; synthetic training IC profiles are not production healthcare authentication.
- Speech and RAG benchmarks were run on synthetic Malay/code-mixed datasets and automated scoring rather than human patients, clinicians, or real clinic phone lines.
