<div align="center">

# 🎙️ SuaraKlinik — Voice-Based AI Clinic Receptionist

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Qwen3](https://img.shields.io/badge/LLM-Qwen3--1.7B-00D4FF?style=for-the-badge)](https://lmstudio.ai)
[![RAG](https://img.shields.io/badge/RAG-ChromaDB%20%2B%20E5--Small-0EA5E9?style=for-the-badge)](https://www.trychroma.com)
[![Faster-Whisper](https://img.shields.io/badge/STT-faster--whisper-1E293B?style=for-the-badge)](https://github.com/SYSTRAN/faster-whisper)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://sqlite.org)

*Final Year Project (B.Eng. Hons. Intelligent Systems Engineering, UiTM Shah Alam)*

</div>

> **Setup Note:** Local model weights (`models/`), runtime databases (`*.sqlite3`), and `.env.local` are intentionally excluded from version control. Copy `.env.example` to `.env.local` and run `SETUP_RAG.cmd` / `SETUP_VOICE.cmd` before starting the server.

---

# SuaraKlinik — FYP Prototype 0.8.0 (VisKlinik Clinic Scenario)

**SuaraKlinik** is the Bahasa Melayu voice-based AI receptionist prototype, configured for **VisKlinik** (an accepted fictional Malaysian private ophthalmology / eye specialist clinic scenario in Shah Alam, Selangor). All clinic facts, doctors, prices, panels, facilities, contacts, patient profiles, and appointments are fictional development data. User development acceptance is recorded in `knowledge/approvals/`; supervisor approval and real-clinic verification are not recorded. Earlier drafts and test exports are preserved.

## Start

1. Keep LM Studio open with `qwen3-1.7b` loaded, reasoning Off, and its local server on `http://127.0.0.1:1234/v1` (optional for rule-only/source-fallback checks, required for Qwen answer selection).
2. Double-click `START_RECEPTIONIST.cmd` in this folder. The launcher uses `.venv\Scripts\python.exe` if present, or falls back to the interpreter in `runtime-python.local`.
3. Open `http://127.0.0.1:8766/` (defaults to `#receptionist`, the combined **Kaunter digital**). You can also switch to `#questions` (**Maklumat klinik**), `#appointments` (**Temu janji**), and `#registration` (**Profil pesakit**). Legacy `#conversation` links route to `#receptionist`.
4. Open **Alat pembangunan** at the bottom of the page to verify RAG readiness, connect LM Studio, rebuild the knowledge index, and export CSV/TXT/JSON session records before refreshing.

## Kaunter digital & voice modes (0.8.0)

`#receptionist` simulates a browser-based receptionist call combining clinic FAQs, safety boundaries, patient profile checks, and appointment workflows (`receptionist.py` + `conversation.py`). No real clinic phone line, call transfer, SMS, or WhatsApp integration exists.

- **Hands-free browser call (`Hubungi VisKlinik`):** Implemented in `static/pages/conversation-call.js` and `static/components/call-microphone.js`. Speaks assistant replies via configured TTS (`openai/gpt-4o-mini-tts` default, optional Gemini / Edge TTS), listens with client-side silence detection, and sends recognised speech with `input_mode: "hands_free"` (`transcript_reviewed: false`). Profile-lookup steps force local Whisper only.
- **Text / reviewed voice mode (`Mula dengan teks` or `#questions`):** Implemented in `static/pages/conversation-voice.js` and `static/components/voice.js`. Supports microphone recording or audio-file upload with manual transcript review (`record -> transcribe -> review/edit -> Gunakan teks -> Hantar`).
- **Speech providers:** Local `faster-whisper` base (`ms-beam5-vad-clinic-v2`) and optional online ElevenLabs `scribe_v2_realtime` (short-lived single-use browser tokens minted on the server via `scribe.py` and `data/scribe_credentials.py`; API keys stay on the server).
- **Explicit confirmation invariant:** Recording, transcription, playback, and ordinary menu choices never commit an appointment. Every booking, reschedule, or cancellation requires a readback preview first. In hands-free mode, confirmation requires the exact action-specific spoken phrase:
  - `sahkan tempahan`
  - `sahkan perubahan`
  - `sahkan pembatalan`
- **Supported bounded language patterns:** Spoken menu selections (`pilihan satu`, `kembali ke menu utama`), code-mixed booking/FAQ phrases (e.g. `"Saya nak book appointment"`), natural Malay dates and clock times (`spoken_input.py`), FAQ interruptions during appointment steps, and call endings (e.g. `"Tak ada soalan, terima kasih"`). Ending a call or using `batal proses` discards an unconfirmed draft without cancelling confirmed appointments.

## Clinic knowledge & restricted RAG

`clinic_data.json` is the editable master for clinic facts, doctor schedules, policies, and 50 FAQ templates (47 indexed administrative FAQs plus 3 safety-related entries enforced by fixed runtime rules). Edit `clinic_data.json`, increment its `version`, save, and click **Bina semula indeks pengetahuan** (or run `rag.py`) to regenerate `knowledge/VisKlinik_FAQ_50_Active.txt`, `knowledge/clinic_knowledge.md`, `knowledge/index_manifest.json`, and the Chroma vector index while preserving existing appointments.

Local ONNX `intfloat/multilingual-e5-small` embeddings and Chroma retrieve approved passages (`rag.py`, `e5_embeddings.py`). Qwen selects approved `answer_ids` through a strict JSON schema rather than generating unrestricted clinical or administrative wording. The app validates the selection and explicitly distinguishes `rag_grounded`, `rag_source_fallback`, `rag_missing`, `rag_unavailable`, `safety_fixed`, and `sqlite_form`. See `RAG_GUIDE.html` and `DERMKLINIK_EDIT_GUIDE.html` for details.

## Fictional appointments & training patient profiles

- **Patient profiles (`#registration` and `#patientIntake`):** Managed by `data/patient_profiles.py` using synthetic training ICs only (`000000-00-XXXX`, stored as SHA-256 digests). Full 12-digit ICs are blocked in chat and FAQ inputs. Verified lookups issue short-lived signed `patient_access` tokens (15 minutes) and return recent history for that single profile. Do not enter real patient details or real ICs.
- **Schedules & slots:** Dr. Farah Aina works Mon/Wed/Fri; Dr. Daniel Hakim works Tue/Thu/Sat. Weekdays are 09:00–17:00 (lunch 13:00–14:00); Saturday is 09:00–13:00; Sunday is closed. Slots last 30 minutes, up to 30 days ahead.
- **Closure calendar:** `knowledge/selangor_closures.json` covers **29 October 2026 through 31 December 2027** (published Selangor federal/state holidays plus Sunday replacement days; Islamic calendar dates remain subject to official announcement). Unreviewed dates beyond `2027-12-31` are blocked automatically.
- **Database safety:** Active appointments and training profiles live in `data/visklinik.sqlite3` (legacy records remain untouched in `data/clinic.sqlite3` and `data/dermklinik.sqlite3`). Previews expire after 10 minutes, availability is rechecked inside a transaction at confirmation, a unique index prevents double bookings, duplicate confirmations are idempotent, and failed reschedules preserve the original booking.

## Project files & software verification

- Backend: `app.py`, `engine.py`, `intent_taxonomy.py`, `receptionist.py`, `conversation.py`, `spoken_input.py`, `appointments.py`, `scenario.py`, `rag.py`, `e5_embeddings.py`, `voice.py`, `scribe.py`, `prepare_launch.py`.
- Data layer (`data/`): `appointment_database.py`, `patient_profiles.py`, `retrieval_index.py`, `csv_exports.py`, `json_files.py`, `scribe_credentials.py`.
- Frontend (`static/pages/` & `static/components/`): `index.html`, `app.js`, `appointments.js`, `conversation.js`, `conversation-call.js`, `conversation-voice.js`, `patient-intake.js`, `registration.js`, `call-microphone.js`, `scribe.js`, `voice.js`, `style.css`.
- Run automated software checks (using temporary databases and mocks; safe for active data):
  `python -m unittest -q test_engine test_intent_taxonomy test_appointments test_rag test_voice test_dermklinik test_conversation test_patient_intake`

## Current scope limits & pending FYP work

- Software unit tests verify application invariants; they are **not** formal ASR accuracy, intent accuracy/F1, clinical safety, or user-acceptance evaluation results.
- `intent_taxonomy.py` implements the proposal's 12 intent classes (`proposal_intent` in `/api/question` and CSV exports, plus optional Qwen 12-class JSON-schema classification) alongside `engine.py`'s legacy 11-class runtime router (`intents`) so existing DermKlinik `price`/`parking` FAQs and regression tests stay intact. The separate 240-row 12-class dataset (`06_Datasets/intent_dataset_12class_240.csv`) and 45-to-12 mapping (`06_Datasets/intent_label_mapping.csv`) keep `validation` (60) and `test` (60) unseen for separate evaluation.
- All data is fictional and bound to `127.0.0.1`; demo/training IC profiles are not production healthcare authentication.
