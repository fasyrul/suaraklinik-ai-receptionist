# Guided appointment conversation — version 0.6.0

Open http://127.0.0.1:8766/#conversation. This new section accepts typed replies and answer buttons. The existing appointment forms and FAQ voice controls remain available. Version 0.7.0 adds reviewed microphone/audio input and optional spoken replies. Read GUIDED_VOICE_GUIDE.md for the current voice flow.

## Try booking

1. Type “Saya nak buat temu janji” in Mesej temu janji, or choose Tempahan baharu.
2. Give the demo identity, for example “Pesakit Demo 01” or “P001”.
3. Choose Konsultasi baharu or Susulan.
4. Choose a doctor, or type a clear name such as “Dr Nadia”.
5. Choose a date from the database's available dates, or type its YYYY-MM-DD value or numbered option.
6. Choose an offered time. You can type the displayed Malay time, an offered HH:MM time or its option number.
7. Read the patient, doctor, consultation type, date and time. No booking exists yet. Type “sahkan” or click Sahkan only if the details are correct.
8. Save the appointment code returned after success. Use Eksport log temu janji in the existing appointment section to preserve the database-action evidence.

## Change or cancel a booking

Choose Tukar masa temu janji and enter an existing appointment code. The assistant offers different available slots for the same doctor. Review both old and new date/time, then explicitly confirm. The appointment code stays the same.

Choose Batalkan temu janji and enter the code to cancel an existing booking. Read the appointment details and explicitly confirm. “Batal proses” has a different purpose: it stops the current conversation without performing the pending booking, reschedule or cancellation.

## Check correction and confirmation

At a booking/reschedule preview, “tukar masa” discards that conversational preview and asks for a date/time again. “Sahkan” before a new preview cannot book the old choice. “Ya” alone does not confirm. Unknown or ambiguous choices prompt the user again. No automatic spell correction or guessed slot selection is used.

Current recognition is deliberately limited to the supported workflow and explicit choices. It is a deterministic conversation controller using the existing database functions. Qwen does not decide or execute database changes. General clinic questions remain in Tanya soalan; this is not yet a general multi-topic chat assistant.

## What is saved?

Confirmed appointments and audit events persist in data/dermklinik.sqlite3. The chat session is temporary: it expires after 30 minutes without activity and is lost if the server restarts. The page history is lost on refresh. Sesi baharu starts another conversation; it does not cancel confirmed appointments. Use Simpan perbualan TXT before refreshing to save a transcript in the browser's Downloads folder. The separate appointment-log export saves an action CSV in the project exports folder and offers a download.

If a response is lost, use Cuba permintaan sama. The same request ID is retried; cached responses and the database confirmation token prevent executing the same confirmed action twice. Do not start a second booking to recover a missing response. Look up the returned code or inspect the appointment list if needed.

No production identity verification is implemented. These are fictional demo patients and records. During speech integration, transcription review and explicit action confirmation must be preserved.

## Verification

88 software test methods passed, including 14 new conversation checks using temporary databases. They cover preview/confirmation, request retries, repeated confirmation, abandoned actions, changed previews, reference-preserving reschedule/cancellation, competing bookings, expiry, stale revisions, invalid choices, negated/ambiguous details, safety interruptions, isolated sessions and the local HTTP route/origin restriction.

The live browser check collected a booking through its preview, then stopped the process without confirming. Both existing appointment rows were unchanged. These are development checks, not final user-study or speech-accuracy results.
