# Change DermKlinik later

Prototype 0.5.0 · accepted fictional development scenario · 29 October 2026

## Your editable master

Open clinic_data.json in VS Code. This is the active master for facts, policies, doctor schedules and FAQ templates. The original review pack is a historical draft. The generated TXT, Markdown and Chroma files are outputs; editing them will not change the master.

All clinic details remain fictional. The acceptance record means you accepted them for development; it does not record supervisor approval or verification by a real clinic. Phone numbers, email, website and address are demonstration placeholders.

## Example: change consultation fees

1. Make a backup of clinic_data.json.
2. Change consultation_price from RM150 to your chosen amount, and followup_price if needed. Keep the JSON quotation marks and commas.
3. Increase version, for example from dermklinik-1.0 to dermklinik-1.1. Save the file.
4. In the prototype, open Status pengetahuan dan kemas kini and click Bina semula indeks pengetahuan. Wait for the ready message. Export any unsaved test records, then refresh the page to reload the reference card and appointment choices.
5. Ask the fee question again, inspect its source/version, and export a new development test. Earlier CSVs remain evidence of their original version.

FAQ answers use placeholders such as ${new_fee} and ${followup_fee}. They are filled from the master at rebuild, so you do not need to replace the same price in many answer copies. Keep placeholders intact when only changing the underlying value.

## What can you edit?

Use name, location, full_address and contact for clinic details; consultation_price, followup_price, payment_methods and insurance_panels for administrative facts; parking and policies for facilities and policy wording. These are fictional scenario choices, not medical advice or legal rules.

Use hours for clinic opening times. Use specialists → roster for each doctor's sessions, and appointment_settings → lunch for the weekday break. Days in a doctor roster use 0=Monday through 6=Sunday. Times use 24-hour HH:MM. The current two-doctor FAQ templates expect both doctor entries to remain present. Removing a doctor or changing the number of doctors needs a coordinated template/routing update.

## Schedule and booking changes

The current scenario uses 30-minute slots, a 30-day horizon and a ten-minute confirmation preview. Each offered slot must fit the clinic hours, doctor's roster, lunch rule and reviewed closure calendar. A FAQ does not establish live availability; only the appointment database can do that.

Rebuild also refreshes the future schedule snapshot. Existing appointments are retained and are never silently moved or cancelled. Review affected appointments after changing hours or removing availability. Export the appointment log before substantial schedule changes.

Keep specialist IDs stable for the same person. Do not rename an existing ID to a different doctor: the app rejects this to preserve booking history. Add a new ID and coordinate the templates/routing for a new doctor. A name correction requires a reviewed migration rather than overwriting historical identity.

## Holiday calendar

knowledge/selangor_closures.json covers 29 October through 31 December 2026 only. It includes published remaining Selangor closures and the applicable Sunday replacement. Review official dates, add any new declarations and extend coverage before offering dates beyond that period. Unreviewed dates are blocked. Save and rebuild after changing the calendar.

## Add or remove FAQs

There are 50 accepted records: 47 administrative RAG records and three safety-related records. Safety and emergency requests use fixed runtime policies rather than allowing a retrieved passage to authorise medical advice.

Each faq_records entry has a unique ID, question_template, answer_template, facet, approval flag and index policy. To retire an administrative answer, set its approved flag to false and rebuild; unsupported questions should then receive a missing-information response. Do not disable safety rules by removing their review entries.

Adding a genuinely new subject needs both a new approved FAQ record and a corresponding relevance route in scenario.py, with regression checks. The current route allows one canonical answer per facet; adding duplicate answers under one facet is rejected. More paraphrases should become test questions for that canonical answer. Do not simply paste thousands of unreviewed Q&A pairs into the index.

## Files to keep

data/dermklinik.sqlite3 contains current fictional appointments. data/clinic.sqlite3 preserves the previous scenario's records. Do not delete either database to apply an edit. Original review drafts stay in knowledge/drafts; acceptance snapshots stay in knowledge/approvals. knowledge/DermKlinik_FAQ_50_Active.txt is regenerated from the current master for reading or supervisor discussion.

## After every revision

Repeat checks for the facts and workflows you changed, including known answers, unknown information, medical boundaries and appointment confirmation. Keep the scenario/index version with each export. These development checks do not replace a separate unseen final evaluation dataset. Changing facts after a final evaluation requires the affected evaluation to be repeated.
