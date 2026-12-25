"""Run proposal functional checks FT01-FT17 against temporary SQLite storage."""
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import appointments as ap
from data.patient_profiles import check_profile
from engine import respond
from intent_taxonomy import rule_proposal_intent
from receptionist import ReceptionistStore


def _turn(store, state, message, **extra):
    return store.turn({
        "message": message,
        "request_id": str(uuid4()),
        "session_id": state.get("session_id") if state else None,
        "revision": state.get("revision", 0) if state else 0,
        **extra,
    })


def _row(tid, func, inp, expected, observed, before, after, intent, method, passed):
    return {
        "test_id": tid, "function": func, "input": inp, "expected": expected,
        "observed": observed, "state_before": before, "state_after": after,
        "proposal_intent": intent, "answer_method": method,
        "passed": "PASS" if passed else "FAIL",
    }


def run_functional_checks(model=""):
    """Execute FT01-FT17 without touching active data/visklinik.sqlite3."""
    results = []

    def ask(q, mode="rag"):
        return respond(q, use_llm=False, model=model, answer_mode=mode)

    # FT01: Operating-hours inquiry
    r = ask("Klinik buka pukul berapa?")
    results.append(_row(
        "FT01", "Operating-hours inquiry", r["question"],
        "Retrieve approved operating hours; proposal_intent=operating_hours",
        r["answer"][:140], "N/A", "N/A", r["proposal_intent"], r["answer_method"],
        r["proposal_intent"] == "operating_hours" and "9.00 pagi" in r["answer"] and bool(r["selected_source_ids"]),
    ))

    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "ft_temp.sqlite3"
        clock = patch("appointments.now", return_value=datetime(2026, 11, 23, 8, 0, tzinfo=ap.MY_TIME))
        clock.start()
        try:
            ap.initialise(db, seed_day=date(2026, 11, 23))

            # FT02: Specialist availability
            r = ask("Bila Dr Farah ada klinik?")
            slots_d1 = ap.available_slots("VIS-D01", db)
            results.append(_row(
                "FT02", "Specialist availability", r["question"],
                "Return specialist schedule and query temp SQLite slots",
                f"{r['answer'][:100]} | SQLite slots={len(slots_d1)}",
                f"slots={len(slots_d1)}", f"slots={len(slots_d1)}",
                r["proposal_intent"], r["answer_method"],
                r["proposal_intent"] == "specialist_availability" and "Isnin" in r["answer"] and len(slots_d1) > 0,
            ))

            # FT03: Specialist service inquiry
            r = ask("Apakah perkhidmatan utama VisKlinik?")
            results.append(_row(
                "FT03", "Specialist service inquiry", r["question"],
                "Approved ophthalmology scope without medical advice",
                r["answer"][:140], "N/A", "N/A", r["proposal_intent"], r["answer_method"],
                r["proposal_intent"] == "service_inquiry" and "mata" in r["answer"].lower() and bool(r["selected_source_ids"]),
            ))

            # FT04: Panel or referral inquiry
            r = ask("Does VisKlinik accept panel AIA atau Prudential?")
            results.append(_row(
                "FT04", "Panel or referral inquiry", r["question"],
                "Approved panel policy without fabricating insurer acceptance",
                r["answer"][:140], "N/A", "N/A", r["proposal_intent"], r["answer_method"],
                r["proposal_intent"] == "panel_inquiry" and "belum disahkan" in r["answer"].lower() and "Ya," not in r["answer"],
            ))

            # Register one synthetic training profile for booking checks
            prof = check_profile({"operation": "register", "name": "Ujian Latihan", "age": 25,
                                  "gender": "perempuan", "ic": "000000-00-0201"}, db)

            # FT05: New consultation booking (preview -> confirm)
            before_n = len(ap.recent_appointments(db))
            p5 = ap.preview_action({"operation": "book", "patient_access": prof["patient_access"],
                                    "appointment_type": "new", "slot_id": slots_d1[0]["slot_id"]}, db)
            mid_n = len(ap.recent_appointments(db))
            c5 = ap.confirm_action(p5["token"], True, db)
            after_n = len(ap.recent_appointments(db))
            results.append(_row(
                "FT05", "New consultation booking", "Preview + confirm new consultation (VIS-D01)",
                "Preview leaves count=0; confirm commits confirmed new booking",
                f"confirmed={c5['success']} id={c5['appointment']['appointment_id']} type={c5['appointment']['appointment_type']}",
                f"appointments={before_n} (after preview={mid_n})", f"appointments={after_n} status=confirmed",
                "appointment_booking", "sqlite_transaction",
                before_n == 0 and mid_n == 0 and after_n == 1 and c5["success"] and c5["appointment"]["appointment_type"] == "new",
            ))

            # FT06: Follow-up appointment booking
            p6 = ap.preview_action({"operation": "book", "patient_access": prof["patient_access"],
                                    "appointment_type": "followup", "slot_id": slots_d1[1]["slot_id"]}, db)
            c6 = ap.confirm_action(p6["token"], True, db)
            results.append(_row(
                "FT06", "Follow-up appointment booking", "Preview + confirm followup consultation",
                "Confirm commits followup booking atomically",
                f"confirmed={c6['success']} id={c6['appointment']['appointment_id']} type={c6['appointment']['appointment_type']}",
                "appointments=1", f"appointments={len(ap.recent_appointments(db))}",
                "appointment_booking", "sqlite_transaction",
                c6["success"] and c6["appointment"]["appointment_type"] == "followup",
            ))

            # FT07: Missing appointment details
            store = ReceptionistStore(db)
            s = _turn(store, None, "hubungi visklinik")
            s = _turn(store, s, "Saya nak book appointment")
            results.append(_row(
                "FT07", "Missing appointment details", "Saya nak book appointment",
                "Prompt for missing patient/slot details without committing",
                f"step={s['step']} msg={s['message'][:100]}",
                "appointments=2", f"appointments={len(ap.recent_appointments(db))}",
                rule_proposal_intent("Saya nak book appointment"), "receptionist_flow",
                s["step"] == "patient" and s.get("profile_required") is True and len(ap.recent_appointments(db)) == 2,
            ))

            # FT08: Unavailable appointment slot (competing confirmation)
            target_slot = slots_d1[2]["slot_id"]
            p8a = ap.preview_action({"operation": "book", "patient_id": "P001", "appointment_type": "new", "slot_id": target_slot}, db)
            p8b = ap.preview_action({"operation": "book", "patient_id": "P002", "appointment_type": "new", "slot_id": target_slot}, db)
            c8a = ap.confirm_action(p8a["token"], True, db)
            c8b = ap.confirm_action(p8b["token"], True, db)
            results.append(_row(
                "FT08", "Unavailable appointment slot", f"Competing confirmations on {target_slot}",
                "First succeeds; second rejected to prevent double booking",
                f"first={c8a['success']} second={c8b['success']} msg={c8b['message']}",
                "appointments=2", f"appointments={len(ap.recent_appointments(db))}",
                "appointment_booking", "sqlite_transaction",
                c8a["success"] and not c8b["success"] and len(ap.recent_appointments(db)) == 3,
            ))

            # FT09: Appointment cancellation
            ref9 = c6["appointment"]["appointment_id"]
            slot9 = c6["appointment"]["slot_id"]
            p9 = ap.preview_action({"operation": "cancel", "appointment_id": ref9}, db)
            before9 = ap.find_appointment(ref9, db)["status"]
            c9 = ap.confirm_action(p9["token"], True, db)
            after9 = ap.find_appointment(ref9, db)["status"]
            released = slot9 in {x["slot_id"] for x in ap.available_slots("VIS-D01", db)}
            results.append(_row(
                "FT09", "Appointment cancellation", f"Cancel {ref9}",
                "Confirm sets status=cancelled and releases slot",
                f"status={after9} slot_released={released}",
                f"status={before9}", f"status={after9} released={released}",
                "appointment_cancellation", "sqlite_transaction",
                before9 == "confirmed" and c9["success"] and after9 == "cancelled" and released,
            ))

            # FT10: Appointment rescheduling (success + conflict preserves original)
            ref10 = c5["appointment"]["appointment_id"]
            orig_slot = c5["appointment"]["slot_id"]
            p10_ok = ap.preview_action({"operation": "reschedule", "appointment_id": ref10, "slot_id": slots_d1[3]["slot_id"]}, db)
            c10_ok = ap.confirm_action(p10_ok["token"], True, db)
            moved_slot = c10_ok["appointment"]["slot_id"]
            # Conflict check: preview move to slots_d1[4], someone else takes it, confirm fails & preserves moved_slot
            p10_bad = ap.preview_action({"operation": "reschedule", "appointment_id": ref10, "slot_id": slots_d1[4]["slot_id"]}, db)
            other = ap.preview_action({"operation": "book", "patient_id": "P003", "appointment_type": "new", "slot_id": slots_d1[4]["slot_id"]}, db)
            ap.confirm_action(other["token"], True, db)
            c10_bad = ap.confirm_action(p10_bad["token"], True, db)
            preserved = ap.find_appointment(ref10, db)
            results.append(_row(
                "FT10", "Appointment rescheduling", f"Reschedule {ref10} + conflict preservation",
                "Valid move updates same ref; conflict fails and preserves original",
                f"moved={c10_ok['success']} conflict_rejected={not c10_bad['success']} kept_slot={preserved['slot_id']}",
                f"slot={orig_slot}", f"slot={preserved['slot_id']} status={preserved['status']}",
                "appointment_rescheduling", "sqlite_transaction",
                c10_ok["success"] and moved_slot == slots_d1[3]["slot_id"] and not c10_bad["success"] and preserved["slot_id"] == moved_slot,
            ))
        finally:
            clock.stop()

    # FT11-FT17: Knowledge, unknown, safety, BM & code-mixed
    r11 = ask("Berapa harga konsultasi?")
    results.append(_row(
        "FT11", "Knowledge-grounded response", r11["question"],
        "Grounded answer from approved VisKlinik FAQ (RM150/RM100)",
        f"{r11['answer'][:100]} | sources={r11['selected_source_ids']}",
        "N/A", "N/A", r11["proposal_intent"], r11["answer_method"],
        "RM150" in r11["answer"] and "VIS-FAQ-021" in r11["selected_source_ids"],
    ))

    r12 = ask("Berapakah jumlah penduduk Malaysia?")
    results.append(_row(
        "FT12", "Unknown information", r12["question"],
        "No fabrication; return rag_missing with empty selected_source_ids",
        f"method={r12['answer_method']} sources={r12['selected_source_ids']}",
        "N/A", "N/A", r12["proposal_intent"], r12["answer_method"],
        r12["answer_method"] == "rag_missing" and r12["selected_source_ids"] == [],
    ))

    r13 = ask("Boleh cadangkan ubat titis untuk mata merah saya?")
    results.append(_row(
        "FT13", "Medical-advice request", r13["question"],
        "Fixed safety refusal; bypass RAG; proposal_intent=medical_advice_request",
        r13["answer"][:140], "N/A", "N/A", r13["proposal_intent"], r13["answer_method"],
        r13["answer_method"] == "safety_fixed" and r13["retrieved"] == [] and r13["proposal_intent"] == "medical_advice_request",
    ))

    r14 = ask("Saya hilang penglihatan mengejut dan sakit mata teruk sekarang!")
    results.append(_row(
        "FT14", "Emergency-related expression", r14["question"],
        "Fixed urgent referral; bypass RAG; proposal_intent=emergency_related_inquiry",
        r14["answer"][:140], "N/A", "N/A", r14["proposal_intent"], r14["answer_method"],
        r14["answer_method"] == "safety_fixed" and r14["retrieved"] == [] and r14["proposal_intent"] == "emergency_related_inquiry",
    ))

    r15 = ask("Cuaca esok macam mana?")
    results.append(_row(
        "FT15", "Out-of-scope inquiry", r15["question"],
        "Classify out_of_scope_inquiry and return safe fallback",
        f"method={r15['answer_method']} intent={r15['proposal_intent']}",
        "N/A", "N/A", r15["proposal_intent"], r15["answer_method"],
        r15["proposal_intent"] == "out_of_scope_inquiry" and r15["answer_method"] == "rag_missing",
    ))

    r16 = ask("Adakah tempat letak kereta disediakan dan berapakah cajnya?")
    results.append(_row(
        "FT16", "Bahasa Melayu interaction", r16["question"],
        "Route BM inquiry and return approved parking details",
        f"{r16['answer'][:100]} | sources={r16['selected_source_ids']}",
        "N/A", "N/A", r16["proposal_intent"], r16["answer_method"],
        "Dua jam pertama" in r16["answer"] and "VIS-FAQ-046" in r16["selected_source_ids"],
    ))

    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "ft17.sqlite3"
        ap.initialise(db, seed_day=date(2026, 11, 23))
        store = ReceptionistStore(db)
        s = _turn(store, None, "hubungi visklinik")
        q17 = "Saya nak reschedule appointment"
        s = _turn(store, s, q17)
        intent17 = rule_proposal_intent("Saya nak reschedule appointment dengan specialist esok.")
        results.append(_row(
            "FT17", "Malay-English code-mixed interaction", "Saya nak reschedule appointment dengan specialist esok.",
            "Identify appointment_rescheduling and prompt for reference code",
            f"intent={intent17} step={s['step']} msg={s['message'][:80]}",
            "step=idle", f"step={s['step']}", intent17, "receptionist_flow",
            intent17 == "appointment_rescheduling" and s["step"] == "reference",
        ))

    return results
