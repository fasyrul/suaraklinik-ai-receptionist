# Verification history — latest milestone 22 November 2026

Earlier entries describe the version/date at which they were recorded; they are not the current feature status.

## Initial checks — 1 October 2026

## Verified

- 11 Python unittest methods passed. These include 16 earlier clinic-question examples plus additional multi-topic, priority, unknown-information, phrase-boundary, invalid-input, prompt-injection, model-output-validation, fallback and CSV-escaping checks.
- Browser checks returned the expected answers for Sunday closure, Friday 5 p.m. closing, unknown Prudential coverage and unknown parking information.
- After the export improvement, a fresh browser insurance test was exported. The server-saved CSV was opened with a CSV parser and its exact question, answer, rule route and data hash were checked.
- The generated CSV download endpoint returned HTTP 200 with Content-Disposition attachment. The in-app browser did not report a completed download in the initial Blob-based export attempt; this was replaced with a server-saved file plus a normal download link. The saved-file path was verified; a separate browser Downloads-folder copy was not verified.
- The narrow in-app browser layout was visually inspected, including the answer panel, reference facts and export confirmation. A compact preview of the working page is saved alongside the project folder as Clinic_Receptionist_Preview.jpg.
- The app is bound to 127.0.0.1 and worked on port 8765 during verification.

## Not verified / not implemented

- Live LM Studio classification was not tested: the local API at 127.0.0.1:1234 could not be reached. Connector success/failure and output validation were tested with mocks, and the unavailable-server error was checked against the running app.
- No empirical ASR, intent accuracy/F1, safety precision/recall, end-to-end voice latency or user study has been completed by these software tests.
- No microphone, speech recognition, TTS, RAG or real/mock appointment database is implemented in this milestone.
- No Windows double-click launcher interaction was performed by the assistant. The same Python app entry point was launched successfully in the background on this laptop.

All examples are fictional development cases. Passing these checks does not establish general clinical safety or language understanding. The rule baseline and optional assisted classifier must be reported separately from the earlier free-answer LLM prompt experiments.

## Live connection follow-up — 8 October 2026

The local LM Studio API was started on 127.0.0.1:1234 with Qwen3-1.7B-Q8_0 already loaded and Enable Thinking Off. Serve on Local Network was already Off. The prototype connected successfully and its model-assistance checkbox was enabled for qwen3-1.7b.

Three browser requests actually used the model: the English idiom “What would a visit set me back?” and the Malay question “Nak jumpa doktor, kena sediakan berapa duit?” were classified unknown and received clarification; “Kos konsultasi berapa?” was correctly classified price and received the fixed unavailable-price response. A direct classifier control question “Berapa bayaran konsultasi?” returned price.

The browser export saved the prior eight records plus DEV-009 through DEV-011 in FYP_Development_Tests_20261008T135522_4230b83f.csv. The original eight-row export was preserved. See exports/LMStudio_Connection_Check_2026-10-08.txt for configuration, actual categories and timings. These checks confirm connectivity and exposed wording-dependent routing errors; they are not a performance benchmark.

## Core appointment milestone — Prototype 0.2 — 8 October 2026

Router tuning was paused at the user's request. A baseline ZIP preserves the 0.1 source, facts and all saved exports. No original test CSV or proposal document was edited.

SQLite now stores fictional specialists, identities, slots, appointments, pending confirmations and audit events. Availability is checked at preview and again at confirmation. Confirmation is bound to the displayed details, expires after 10 minutes and is idempotent. Booking/cancellation/rescheduling run inside explicit transactions, with a unique index permitting one confirmed appointment per slot.

23 automated tests passed: the 11 text/export/connector regression methods and 12 appointment methods covering preview without a booking, explicit confirmation, duplicate retry, competing confirmations, slot changes after preview, cancellation, successful rescheduling, reschedule conflict preserving the original, rollback after a simulated post-write failure, stale confirmations, expiry, invalid references, specialist restrictions, future weekday slots and persistence. These tests use separate temporary databases.

Browser verification on the live demonstration database:
- A preview for Pesakit Demo 05 / Dr. Aina / 9 October 2026 at 09:00 left the appointment count at zero.
- Confirmation created A-5F3D7C17B0.
- Rescheduling through a second readback/confirmation changed the same record to 12 October 2026 at 10:00.
- A third readback/confirmation cancelled that record and released its slot.
- Export saved six preview/commit events in FYP_Appointment_Log_20261008T145514_7ca0c3a1.csv.

The browser flow uses forms rather than conversational slot extraction. The chat router retains its known classification limitations and 11 pilot categories. RAG, voice, report-aligned 12-class routing, full multi-turn safety evaluation and final held-out studies remain pending.

## RAG milestone — Prototype 0.3 — 9 October 2026

42 distinct software test methods passed: 11 text/connector/export, 12 disposable-database appointment and 19 RAG tests. The added source-replacement test and regression suites were run after the corresponding changes. No live appointment was modified by the RAG checks.

E5 multilingual-small was downloaded from its official public Hugging Face repository at pinned revision 614241f622f53c4eeff9890bdc4f31cfecc418b3. ONNX Runtime CPU FP32 embeds normalised 384-dimensional vectors; no PyTorch installation was required. Chroma persists eight approved fictional FAQ passages. All fit the 200-token maximum, so the configured 30-token overlap is unused. Top 3 retrieval is subject-filtered when possible; the 0.70 score cutoff is uncalibrated.

Restricted generation: Qwen selects approved answer IDs in a JSON schema. The application validates and displays canonical answers, including source fallback for supported topics. Valid IDs alone did not prevent unrelated answers in the first run. A documented FAQ relevance gate was added; it preserves the original intent labels and records rag_topics separately. Unsupported subjects cannot use unrelated retrieved passages as answers. Long/conflicting sources and stale indexes are rejected.

The final repeated live set used the existing qwen3-1.7b server and contained 13 development examples: 4 accepted Qwen selections, 5 approved source fallbacks, 1 missing-information response, 2 fixed safety responses and 1 appointment-form response. Nine model attempts were recorded. All 13 returned the expected behaviour for these examples. The original failures and updated results were preserved in separate CSVs. This is not a formal accuracy or safety estimate. The simple fragment checks were supplemented by reading the answers; the initial Wi-Fi failure illustrates why keyword matches alone are insufficient.

Browser verification at http://127.0.0.1:8766 showed the Prudential unknown response, CK-PANELS passage, source version and fallback method. The one-row browser test was exported and parsed. A screenshot is saved as Clinic_Receptionist_v0.3_RAG_Preview.jpg. Existing confirmed A-12EA026ECE and cancelled A-5F3D7C17B0 records remained present.

The original 0.2 process could not be stopped with the available Windows permissions. It remains on 8765. The upgraded app is on 8766 and the launcher/desktop URL were updated accordingly. No permission bypass was attempted. Thinking Off was verified in the earlier LM Studio setup, not independently checked in today's native UI; the connector's /no_think is a soft instruction. Current requests use temperature 0.2 and maximum 256 output tokens for RAG selection.

RAG_GUIDE.md explains the implementation refinement against the proposal. Free-form LLM wording, final 12-class routing, microphone/Whisper/TTS, guided conversational slot filling, final held-out evaluation and consented user study remain unfinished. Actual peak RAM usage has not been benchmarked.


## Voice milestone 0.4 — 2026-10-11

- 52 automated test methods passed: 42 existing text/appointment/RAG checks plus 10 voice checks. Voice checks cover decoded duration limits, corrupt/empty audio, silence, missing model, empty VAD output, export provenance, request origin and concurrency, no automatic RAG/booking during transcription, and TTS failures.
- Python and JavaScript syntax checks passed.
- Installed faster-whisper 1.2.1, Edge TTS 7.2.8; CPU int8 multilingual Whisper base, pinned Systran revision ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66. Dependencies captured in requirements-voice-lock.txt.
- Live synthetic Malay MP3 passed through real transcription, explicit developer correction, RAG and Edge TTS through HTTP handlers. Original: `Aka boleh datang pukul 10 pagi.` Intended question: `Ahad boleh datang pukul sepuluh pagi?` Corrected submission: `Ahad boleh datang pukul 10 pagi?` Response: `Klinik tutup pada Ahad.` Qwen selection used source fallback. Generated answer audio: 15,408 bytes.
- Raw transcription error is retained in exports/Voice_Synthetic_Development_Check_2026-10-11.json and CSV. This is a synthetic developer test, not human microphone or held-out accuracy evidence.
- User relaunched via the updated launcher; /api/info verified version 0.4.0 on the existing port 8766. The launcher verifies the old listener's ownership before stopping it.
- Browser audio upload and explicit transcript review verified. Final browser export/playback checks recorded separately when complete. Actual microphone permission, recording quality, accent/noise performance and human evaluation remain to be tested by the user.
- The optional classifier checkbox remains separate from Qwen answer selection. Clarified its log message to avoid implying that all model use was bypassed.

Final browser verification on port 8766: synthetic MP3 upload transcribed in 6.44 seconds; raw `Aka...` corrected explicitly to `Ahad...`; separate submit produced the correct closed-Sunday answer. Edge TTS reached playback_started (request 2.989 seconds). Browser CSV export verified raw/reviewed text, correction flags, STT metadata and TTS status. Labelled evidence: exports/Voice_Browser_Synthetic_Check_2026-10-11.csv, with a README identifying the original source export as a developer synthetic test. Real microphone recording remains a user acceptance check.


## Speech compatibility fix 0.4.1 — 2026-10-21

Reproduced the user-facing online-speech failure with edge-tts 7.2.8: WSServerHandshakeError, provider HTTP 403. No user-specific text was sent during diagnosis. The public Edge TTS maintainers describe a required token-format compatibility update in release 7.3.0, with a date-parsing correction in 7.3.1: https://github.com/rany2/edge-tts/pull/492 and https://github.com/rany2/edge-tts/releases/tag/7.3.1 .

Installed and pinned edge-tts 7.3.1 in both speech dependency files. A fresh process generated the same fictional Malay sentence successfully (15,408 MP3 bytes, 2.067 seconds). After restarting the ownership-verified FYP server, the normal port 8766 reported app 0.4.1 and edge-tts 7.3.1. A real /api/voice/speak request returned audio/mpeg, 15,408 bytes in 2.366 seconds. Evidence: exports/TTS_Fix_Developer_Verification_2026-10-21.json.

The previous blanket internet error now distinguishes provider HTTP errors, timeouts, missing dependencies, connection errors and other provider failures. Safe error categories and status codes are returned; provider URLs/tokens are excluded. New CSV fields: tts_package_version, tts_error_code, tts_provider_status, tts_error_message. TTS attempt duration is retained even on failure. Original user exports are unchanged.

All 54 software tests passed, including two additional checks for safe provider-error reporting and timeout classification, plus the HTTP error response and CSV diagnostic fields. JavaScript syntax checks and pip dependency validation passed. No changes were made to appointment routing or recognition accuracy in this patch.

Browser regression: actual Dengar jawapan button reached playback_started; Edge TTS 7.3.1; request 1.315 seconds. CSV FYP_Development_Tests_20261021T134019_f8365e9e.csv is a developer typed/baseline TTS check, not a human voice test. It is identified in the JSON evidence. RAG mode was restored afterwards.


## DermKlinik integration 0.5.0 — 29 October 2026

The user accepted the invented DermKlinik scenario for development and confirmed integration, with future edits allowed. clinic_data.json is the active editable master, version dermklinik-1.0. Its 50 FAQ templates render names, fees, schedules and policies from that master. Forty-seven administrative records are indexed; three safety-related entries correspond to fixed runtime rules. Approval snapshots record user acceptance only, with supervisor approval and real-clinic verification explicitly false. Original review drafts and CSVs remain unchanged.

The RAG policy is now rag-policy-2.0, with individual FAQ facets and a 47-chunk local E5/Chroma index, knowledge-037ff41cff42. All 47 canonical administrative development questions retrieved their expected approved answer source (weekend hours use the general weekly-hours source). This was source-fallback integration checking, not unseen accuracy evaluation. The three initial Qwen attempts failed because LM Studio advertised the installed model without loading it successfully. The model was then loaded on CPU with 2048 context and one parallel prediction. Two subsequent live API checks (AIA, Saturday) and a browser consultation-fee check used valid Qwen selections. The original failed attempts remain in the evidence JSON. /no_think is sent; the current GUI reasoning toggle was not independently reverified. First browser request took 42.178 seconds server-side; no speed improvement claim is made.

All 72 software test methods passed (54 existing, isolated through a legacy fixture; 18 DermKlinik checks). DermKlinik checks cover fact/template changes, unsupported insurers, fixed safety handling, source relevance, doctor rosters, lunch, Saturday sessions, holiday closures, preview/confirmation persistence, reschedule conflicts, calendar boundaries and doctor identity protection. They use development fixtures and temporary appointment databases; they are not final FYP evaluation results.

The active appointment database is data/dermklinik.sqlite3. Dr Nadia works Mon/Wed/Fri; Dr Amir Tue/Thu/Saturday. Slots are 30 minutes, bounded by clinic hours, the weekday lunch break, doctor sessions, the 30-day horizon and reviewed closure coverage. The calendar snapshot covers 29 October–31 December 2026 only; later dates are blocked until reviewed. The original data/clinic.sqlite3 still has its two appointment rows, identical to the pre-integration backup. No historical appointments were renamed or reassigned. Existing rows survive future schedule rebuilds; they are not automatically moved/cancelled if a new schedule conflicts.

The normal server at port 8766 reports 0.5.0 and ready RAG. Browser verification showed DermKlinik branding, both new doctors, half-hour weekday slots excluding lunch, RM150/RM100 reference fees, reviewed holidays excluded from available dates, and a valid DERM-FAQ-021 answer. Whisper was shown ready; the answer's online TTS audio was ready. This does not replace real microphone/speech-accuracy evaluation. The edit guide route returned HTTP 200. The accepted FAQ TXT and editing guide were copied to Desktop FYP_Workspace/06_Datasets/DermKlinik_Review_50/Accepted_Development_v1 beside the unchanged drafts.

Evidence: exports/DermKlinik_Developer_Verification_2026-10-29.json and exports/DermKlinik_0.5_Checked.png. The generated active FAQ TXT is knowledge/DermKlinik_FAQ_50_Active.txt. Before edits the source and original SQLite snapshot were backed up under work/dermklinik_integration_backup_2026-10-29 in the parent workspace.

Remaining work includes unseen/paraphrase development tests, full proposal 12-class alignment, guided voice appointment dialogue, broader safety/negation checks, real-speaker and latency evaluation, and final held-out/user studies. Changing facts creates a new version and requires affected tests to be repeated. Adding a new FAQ subject needs both approved content and a relevance route; the present design does not support blindly importing thousands of unreviewed Q&A pairs.


## Speech vocabulary update — 29 October 2026 (0.5.1)

The speech policy ms-beam5-vad-clinic-v2 adds a short Malay/English clinic vocabulary context to the same local Whisper base model. It does not replace words after decoding. Raw and reviewed text remain distinct in exports. Exact prompt/settings and full comparison outputs are in exports/Voice_Review_2026-10-29.

The two user-provided recordings were development examples. An offline comparison recovered cover, Saturday and tak; one live repetition introduced clinic in place of ini. Continue reviewing transcripts. This is a provisional vocabulary adjustment, not a demonstrated general speech-accuracy improvement. Evaluate fresh speech, unrelated phrases and silence as well as known examples. Single-run timings are not a latency benchmark. Existing baseline CSV/audio files are unchanged.

The colloquial doctor-list question in DEV-002 also exposed a separate FAQ relevance gap. The word list is now supported alongside senarai. This changes FAQ relevance routing, not the proposal's unfinished intent taxonomy. New regression checks preserve raw STT output and cover this doctor-list wording. All 74 software test methods passed in 7.648 seconds after a stalled earlier test worker was stopped and the suite rerun.


## Guided conversation 0.6.0 — 29 October 2026

conversation.py adds server-owned, opaque temporary sessions with revision checks and request-ID replay protection. Typed replies/buttons collect patient/type/doctor/date/time or an existing reference. DB previews supply readback; exact explicit confirmation is required before the existing transactional appointment functions commit. Changing time discards the conversational preview. Batal proses never performs the pending appointment action. Competing slots, expired previews, stale revisions and isolated sessions are checked. Medical/emergency utterances do not execute actions. No model authors appointment actions.

All 88 software methods passed, including 14 new conversation methods, and JavaScript syntax checks passed. The live browser test reached a complete booking preview and then aborted. Both previously existing appointment rows are identical to the pre-change database backup. The normal server reports 0.6.0. Evidence: exports/Guided_Conversation_Verification_2026-10-29.json and exports/Guided_Conversation_0.6_Checked.png. Two audit previews from browser testing remain as development evidence; no test booking was confirmed in the live database.

The conversation currently supports typed replies and button choices. It is a limited deterministic workflow, not open-ended multi-topic chat. Speech input/output integration, intent-taxonomy alignment, production identity verification and formal user/held-out evaluation remain unfinished. Active conversation sessions expire after 30 minutes idle or server restart, while confirmed appointments persist. Client TXT export saves to browser Downloads; appointment audit CSV uses the existing project exports route. Source and DB backup: work/before_guided_conversation_20261029 in the parent workspace.


## Reviewed voice conversation 0.7.0 — 29 October 2026

The guided appointment page now records one reply at a time, uses the existing local Whisper endpoint, displays raw/editable transcription and requires reviewed text to be explicitly sent. Controls block step changes during capture/transcription/review. Recording and pending-review status are coordinated with the FAQ recorder. Starting new input stops speech playback. The existing speech policy ms-beam5-vad-clinic-v2 is unchanged.

Optional Edge TTS reads the current assistant reply and up to five offered choices; automatic reading is opt-in and off by default. JSON/TXT downloads preserve raw/reviewed text, input method, edits, STT model/policy/timing and TTS status/timing. UI metadata is evidence only; it never authorises a database action. Supported Malay option/patient numbers and sentence punctuation were added to the deterministic controller. Exact explicit confirmation is still required.

All 92 software methods passed; 17 conversation checks were rerun after the last spoken-number adjustment and passed. JavaScript syntax checks passed. Tests also assert that transcription/playback endpoints do not advance a conversation or execute appointment confirmation.

Real browser checks used two synthetic Edge TTS MP3s. Saya nak buat temu janji reached review, then only filled the message field after use, and advanced the flow only after Hantar mesej. FAQ recording was disabled during that review. Automatic patient/type prompts generated audio. At a booking preview, synthetic Sahkan was transcribed and used to fill the field without being submitted: no appointment changed. The demo was then aborted. All three existing appointment rows exactly match the pre-change SQLite backup. No live booking was confirmed during this check.

One long read-back TTS attempt timed out. Manual retry returned playable audio. Recorded final TTS request durations were approximately 22.9, 6.7 and 23.3 seconds in this synthetic UI run; this is not a speed benchmark or a real-time performance claim. Text remained usable. The complete failure/retry note is preserved in exports/Guided_Voice_Development_2026-10-29/Verification.json; final exported entry status reflects the final attempt.

Browser automation stalled while waiting for audio-upload UI state on two calls; subsequent read-only DOM checks showed transcription complete and no browser console errors. Human microphone/permission/device validation, recognition accuracy, mixed-language/noise/speaker tests, interruption reliability, provider latency and production authentication remain outstanding. This release is a reviewed turn-by-turn prototype, not continuous hands-free conversation. Source/DB backup is in work/before_conversation_voice_20261029 of the parent workspace.

Guide: GUIDED_VOICE_GUIDE.md. Evidence: exports/Guided_Voice_Development_2026-10-29 (JSON/TXT transcripts, verification, screenshot and explicitly labelled synthetic fixtures). Audio/TXT/JSON user downloads go to the browser's download location; appointment audit CSV export still saves to project exports.


## Malay clock wording — 0.7.1, completed 30 October 2026

The controller now handles explicit Malay clock expressions such as sembilan pagi (09:00), sembilan setengah pagi (09:30), dua setengah petang (14:30) and dua belas tengah hari (12:00). Number words, numeric clock formats and a supported day period are converted to a clock value, then matched exactly against the current offered slots. No nearest-slot selection or ASR spelling repair is used. Negated, ambiguous and unsupported wording still prompts for a valid choice. Bare option-number replies remain menu selections; include pagi/petang when stating a clock time.

All 98 software test methods passed, including six added clock-expression checks (23 conversation methods in total). The live browser replay typed the user's correctly recognised Sembilan pagi phrase and verified a 09:00 preview. A second typed phrase dua setengah petang produced a 14:30 preview. Both were aborted, and all four existing appointment rows match the pre-check SQLite snapshot. The unchanged explicit-confirmation rule still governs writes. Whisper base and its vocabulary policy are unchanged; this is a conversation-parsing improvement, not speech-accuracy evidence.

Evidence: exports/Malay_Time_Development_2026-10-30/Verification.json and Malay_Time_0.7.1_Checked.png. Source backup and database snapshot: work/before_malay_times_20261029 in the parent workspace. Recognition accuracy, TTS delays and broader conversation coverage remain separate work.


## Unified receptionist, training patient intake, hands-free call & 2027 calendar — 0.8.0, 22 November 2026

- Current code (`APP_VERSION = "0.8.0"`) combines clinic FAQs, safety boundaries, synthetic training patient profiles (`data/patient_profiles.py`, `#registration`, `#patientIntake`), reviewed voice controls, optional ElevenLabs Scribe v2 Realtime browser tokens (`scribe.py`), and simulated hands-free browser calls (`static/pages/conversation-call.js`, `static/components/call-microphone.js`).
- Fixes verified in this pass: hands-free confirmation readback strips curly/straight/semicolon `Taip sahkan` wording so Edge TTS speaks only the required action-specific spoken confirmation phrase (`sahkan tempahan`, `sahkan perubahan`, `sahkan pembatalan`); FAQ interruptions now answer and resume during `step == 'patient'`; `prepare_launch.py` checks `sys.executable` instead of a hardcoded `.venv` path.
- `knowledge/selangor_closures.json` was extended from `2026-12-31` through `2027-12-31` (`selangor-closures-2026-2027-1`), preserving Q4 2026 dates and adding published 2027 Selangor federal/state holidays and Sunday replacement dates (Islamic dates remain subject to official announcement; dates beyond `2027-12-31` remain blocked). The RAG index was rebuilt cleanly (`knowledge-5d2f24117a62`, 47 chunks, `ready: true`).
- Automated software checks executed in the project `.venv`: **105/105 unittest methods passed** (`Ran 105 tests in 17.244s, OK`) across `test_engine`, `test_appointments`, `test_rag`, `test_voice`, `test_dermklinik`, `test_conversation`, and `test_patient_intake` using temporary databases and mocks. Active `data/dermklinik.sqlite3` and legacy `data/clinic.sqlite3` were not modified by tests.
- JavaScript syntax checks (`node --check`) passed on all 10 frontend JS files, plus targeted Node verification of hands-free confirmation `speechText()` outputs. Live `.venv` status checks confirmed RAG ready, Whisper ready, `edge-tts` `7.3.1` available, and Scribe server credentials configured (without printing key contents).
- Not verified by these software checks: live LM Studio generation, live microphone/Scribe/Edge TTS browser playback, real-speaker ASR accuracy (WER), 12-class intent accuracy/F1, clinical safety evaluation, or formal user evaluation.
- Proposal 12-class alignment added (same date): `intent_taxonomy.py` implements the proposal's 12 intent classes (`operating_hours`, `specialist_availability`, `service_inquiry`, `panel_inquiry`, `appointment_booking`, `appointment_cancellation`, `appointment_rescheduling`, `clinic_location`, `contact_information`, `medical_advice_request`, `emergency_related_inquiry`, `out_of_scope_inquiry`) alongside `engine.py`'s legacy 11-class router, adding `proposal_intent` and `proposal_intent_route` to `/api/question` responses and CSV exports (`data/csv_exports.py`) plus optional structured Qwen 12-class classification. Separate dataset files created in `06_Datasets/`: `intent_dataset_12class_240.csv` (240 unique rows: 12 classes × 20, 120 dev / 60 val / 60 test, 120 BM / 120 BM–English, zero cross-split translation pair leaks; 204 reused from `intent_dataset.csv` + 36 tagged gap-fills) and `intent_label_mapping.csv` (45-to-12 mapping); original `intent_dataset.csv` unchanged. Development-split-only rule sanity check matched 120/120 (`validation` and `test` kept unseen). Full `.venv` test suite after adding `test_intent_taxonomy.py`: **111/111 unittest methods passed** (`Ran 111 tests in 14.961s, OK`).
