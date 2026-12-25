from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import appointments
from data.appointment_database import connection
from data.patient_profiles import ProfileError, appointments_by_last_four, check_profile, verified_patient
from receptionist import ReceptionistStore


class PatientIntakeTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "training.sqlite3"
        clock = patch("appointments.now", return_value=datetime(2026, 11, 23, 8, tzinfo=appointments.MY_TIME))
        clock.start()
        self.addCleanup(clock.stop)
        appointments.initialise(self.db)

    def register(self):
        return check_profile({"operation": "register", "name": "Aina Latihan", "age": 28,
                              "gender": "perempuan", "ic": "000000-00-0101"}, self.db)

    def test_register_lookup_and_history_are_linked_to_one_profile(self):
        profile = self.register()
        pid = verified_patient(profile["patient_access"])
        self.assertEqual(verified_patient(self.register()["patient_access"]), pid)
        self.assertEqual(profile["history"], [])
        specialist = appointments.catalog(self.db)["specialists"][0]["specialist_id"]
        slot = appointments.available_slots(specialist, self.db)[0]
        preview = appointments.preview_action({"operation": "book", "patient_access": profile["patient_access"],
            "appointment_type": "followup", "slot_id": slot["slot_id"]}, self.db)
        self.assertEqual(appointments.recent_appointments(self.db), [])
        booking = appointments.confirm_action(preview["token"], True, self.db)
        self.assertTrue(booking["success"])
        returning = check_profile({"operation": "lookup_last_four", "last_four": "0101"}, self.db)
        self.assertEqual(returning["name"], "Aina Latihan")
        self.assertEqual(len(returning["history"]), 1)
        self.assertEqual(returning["history"][0]["appointment_type"], "followup")
        another = check_profile({"operation": "lookup", "ic": "000000000001"}, self.db)
        self.assertEqual(another["history"], [])
        with connection(self.db) as conn:
            stored = conn.execute("SELECT ic_digest FROM patient_profiles WHERE patient_id=?", (pid,)).fetchone()
            self.assertNotIn("000000000101", stored["ic_digest"])

    def test_update_registered_profile_keeps_booking_history(self):
        profile = self.register()
        patient_id = verified_patient(profile["patient_access"])
        specialist = appointments.catalog(self.db)["specialists"][0]["specialist_id"]
        slot = appointments.available_slots(specialist, self.db)[0]
        preview = appointments.preview_action({"operation": "book", "patient_access": profile["patient_access"],
            "appointment_type": "new", "slot_id": slot["slot_id"]}, self.db)
        self.assertTrue(appointments.confirm_action(preview["token"], True, self.db)["success"])
        ic = "000000-00-0101"
        self.assertEqual(check_profile({"operation": "edit_details", "ic": ic}, self.db),
                         {"name": "Aina Latihan", "age": 28, "gender": "perempuan"})
        check_profile({"operation": "update_details", "ic": ic, "name": "Aina Baharu",
                       "age": 29, "gender": "tidak_dinyatakan"}, self.db)
        current = check_profile({"operation": "lookup_last_four", "last_four": "0101"}, self.db)
        self.assertEqual(current["name"], "Aina Baharu")
        self.assertEqual(verified_patient(current["patient_access"]), patient_id)
        self.assertEqual(len(current["history"]), 1)
        self.assertEqual(check_profile({"operation": "edit_details", "ic": ic}, self.db)["age"], 29)

    def test_invalid_ic_and_forged_access_are_rejected(self):
        for ic in ("991231-18-0101", "000000000999"):
            with self.subTest(ic=ic), self.assertRaises(ProfileError):
                check_profile({"operation": "lookup", "ic": ic}, self.db)
        for digits in (101, "101", "000000000101", "9999"):
            with self.subTest(digits=digits), self.assertRaises(ProfileError):
                check_profile({"operation": "lookup_last_four", "last_four": digits}, self.db)
        with self.assertRaises(appointments.AppointmentError):
            appointments.preview_action({"operation": "book", "patient_access": "bogus",
                "appointment_type": "followup", "slot_id": "unneeded"}, self.db)

    def test_receptionist_routes_code_mixed_consultation_and_clinic_phrases(self):
        def send(store, text, previous=None):
            previous = previous or {}
            return store.turn({"message": text, "request_id": str(uuid4()),
                               "session_id": previous.get("session_id"),
                               "revision": previous.get("revision", 0),
                               "input_mode": "hands_free"})

        for phrase in ("tanya tentang clinik", "Saya nak bertanya pasal klinik.",
                       "Okay, saya nak tanya about clinic", "Pilihan satu, tanya tentang klinik"):
            with self.subTest(phrase=phrase):
                store = ReceptionistStore(self.db)
                started = send(store, "hubungi visklinik")
                faq = send(store, phrase, started)
                self.assertIn("apa yang anda ingin tahu tentang klinik", faq["message"])
                booking = send(store, "saya nak book consultation", faq)
                self.assertEqual(booking["step"], "patient")
                self.assertTrue(booking["profile_required"])
                self.assertEqual(appointments.recent_appointments(self.db), [])

        for phrase in ("saya nak book consultation", "Saya nak tempah konsultasi.",
                       "I want to book a consultation", "Okay, saya nak buat booking"):
            with self.subTest(phrase=phrase):
                store = ReceptionistStore(self.db)
                started = send(store, "hubungi visklinik")
                self.assertEqual(send(store, phrase, started)["step"], "patient")

        store = ReceptionistStore(self.db)
        started = send(store, "hubungi visklinik")
        manage = send(store, "appointment", started)
        self.assertIn("reschedule", [choice["value"] for choice in manage["choices"]])
        negative = send(store, "Saya tak nak book consultation", manage)
        self.assertFalse(negative.get("profile_required", False))

        started = send(store, "hubungi visklinik")
        with patch("receptionist.respond", return_value={"answer": "Jawapan FAQ"}) as respond:
            faq = send(store, "Berapa consultation fee", started)
            self.assertEqual(faq["faq"]["answer"], "Jawapan FAQ")
            respond.assert_called_once()

    def test_receptionist_checks_the_profile_before_asking_visit_type(self):
        store = ReceptionistStore(self.db)
        result = {}
        def turn(message, **fields):
            nonlocal result
            result = store.turn({
                "message": message,
                "request_id": str(uuid4()),
                "session_id": result.get("session_id"),
                "revision": result.get("revision", 0),
                **fields
            })
            return result
        turn("hubungi visklinik")
        self.assertTrue(turn("Saya nak book appointment")["profile_required"])
        self.assertTrue(turn("P001")["profile_required"])
        self.assertEqual(turn("ya pernah")["profile_mode"], "lookup")
        self.assertEqual(turn("saya belum berdaftar")["profile_mode"], "register")
        self.assertIn("halaman Daftar pesakit", result["message"])
        self.assertEqual(turn("sudah daftar")["profile_mode"], "lookup")
        unknown = turn("9999")
        self.assertEqual(unknown["profile_mode"], "lookup")
        self.assertNotIn("profile_matched", unknown)
        profile = self.register()
        kind = turn("kosong satu, kosong satu", input_mode="hands_free")
        self.assertEqual(kind["step"], "kind")
        self.assertTrue(kind["profile_matched"])
        self.assertIn("Terima kasih, Aina Latihan.", kind["message"])
        self.assertNotIn("0101", kind["message"])
        self.assertEqual([c["value"] for c in kind["choices"]], ["new", "followup"])
        turn("new")
        for step in ("doctor", "date", "time"):
            self.assertEqual(result["step"], step)
            turn(result["choices"][0]["value"])
        self.assertEqual(result["step"], "confirm")
        self.assertEqual(result["spoken_confirmation"], "sahkan tempahan")
        for ambiguous in ("sahkan", "ya", "jangan sahkan tempahan"):
            self.assertFalse(turn(ambiguous, input_mode="hands_free")["completed"])
            self.assertEqual(appointments.recent_appointments(self.db), [])
        self.assertTrue(turn("Ya, sahkan tempahan.", input_mode="hands_free")["completed"])
        self.assertEqual(appointments.recent_appointments(self.db)[0]["patient_id"],
                         verified_patient(profile["patient_access"]))

    def test_faq_question_during_patient_step_answers_and_resumes(self):
        store = ReceptionistStore(self.db)
        result = {}
        def turn(message):
            nonlocal result
            result = store.turn({
                "message": message,
                "request_id": str(uuid4()),
                "session_id": result.get("session_id"),
                "revision": result.get("revision", 0),
            })
            return result
        turn("hubungi visklinik")
        self.assertEqual(turn("Saya nak book appointment")["step"], "patient")
        with patch("receptionist.respond", return_value={"answer": "Yuran konsultasi RM150."}) as mock_faq:
            interrupted = turn("Berapa harga konsultasi?")
            mock_faq.assert_called_once()
        self.assertEqual(interrupted["step"], "patient")
        self.assertTrue(interrupted["profile_required"])
        self.assertEqual(interrupted["faq"]["answer"], "Yuran konsultasi RM150.")
        self.assertIn("Pernahkah anda berdaftar", interrupted["message"])
        self.assertEqual(turn("pernah")["profile_mode"], "lookup")
        with patch("receptionist.respond", return_value={"answer": "Ada 10 petak parkir."}):
            interrupted_lookup = turn("Ada parking?")
        self.assertEqual(interrupted_lookup["step"], "patient")
        self.assertEqual(interrupted_lookup["profile_mode"], "lookup")
        self.assertEqual(interrupted_lookup["faq"]["answer"], "Ada 10 petak parkir.")
        self.assertEqual(appointments.recent_appointments(self.db), [])

    def test_polite_clinic_inquiry_and_session_end_phrases(self):
        def send(store, text, previous=None):
            previous = previous or {}
            return store.turn({
                "message": text,
                "request_id": str(uuid4()),
                "session_id": previous.get("session_id"),
                "revision": previous.get("revision", 0),
            })

        clinic_phrases = (
            "saya nak tanya pasal klinik boleh",
            "saya nak tanya pasal klinik boleh tak?",
            "saya nak tanya pasal klinik boleh?",
            "i nak tanya pasal klinik",
            "boleh saya tanya pasal klinik ni?",
        )
        for phrase in clinic_phrases:
            with self.subTest(clinic_phrase=phrase), patch("receptionist.respond") as mock_faq:
                store = ReceptionistStore(self.db)
                started = send(store, "hubungi visklinik")
                reply = send(store, phrase, started)
                mock_faq.assert_not_called()
                self.assertIn("apa yang anda ingin tahu tentang klinik", reply["message"])
                self.assertTrue(reply["call_active"])

        end_phrases = (
            "tamatkan sesi ini",
            "tamat sesi ini",
            "saya nak tamatkan sesi ini",
            "boleh tamatkan sesi ini?",
            "pilihan 3 tamat sesi",
            "end session",
        )
        for phrase in end_phrases:
            with self.subTest(end_phrase=phrase), patch("receptionist.respond") as mock_faq:
                store = ReceptionistStore(self.db)
                started = send(store, "hubungi visklinik")
                in_faq = send(store, "saya nak tanya pasal klinik", started)
                ended = send(store, phrase, in_faq)
                mock_faq.assert_not_called()
                self.assertFalse(ended["call_active"])
                self.assertIn("Terima kasih", ended["message"])

        store = ReceptionistStore(self.db)
        started = send(store, "hubungi visklinik")
        in_faq = send(store, "saya nak tanya pasal klinik", started)
        with patch("receptionist.respond", return_value={"answer": "Jawapan FAQ"}) as mock_faq:
            real_question = send(store, "saya nak tanya pasal harga klinik", in_faq)
            self.assertEqual(real_question["faq"]["answer"], "Jawapan FAQ")
            session_question = send(store, "Bilakah sesi konsultasi Dr. Farah?", real_question)
            self.assertTrue(session_question["call_active"])
            self.assertEqual(mock_faq.call_count, 2)

    def test_reschedule_and_cancel_using_last_four_digits(self):
        profile = self.register()
        specialist = appointments.catalog(self.db)["specialists"][0]["specialist_id"]
        slots = appointments.available_slots(specialist, self.db)
        first = appointments.confirm_action(
            appointments.preview_action({"operation": "book", "patient_access": profile["patient_access"],
                "appointment_type": "new", "slot_id": slots[0]["slot_id"]}, self.db)["token"], True, self.db)["appointment"]
        found = appointments_by_last_four("0101", self.db, active_only=True)
        self.assertEqual(found["name"], "Aina Latihan")
        self.assertEqual([item["appointment_id"] for item in found["appointments"]], [first["appointment_id"]])
        store = ReceptionistStore(self.db)
        state = {}
        def turn(message):
            nonlocal state
            state = store.turn({"message": message, "request_id": str(uuid4()),
                                "session_id": state.get("session_id"), "revision": state.get("revision", 0)})
            return state
        turn("hubungi visklinik")
        ask_ic = turn("Saya nak tukar masa temu janji saya")
        self.assertEqual(ask_ic["step"], "reference")
        self.assertEqual(ask_ic["profile_mode"], "lookup")
        picked = turn("kosong satu, kosong satu")
        self.assertEqual(picked["step"], "date")
        self.assertIn("Aina Latihan", picked["message"])
        turn(picked["choices"][0]["value"])
        turn(state["choices"][0]["value"])
        self.assertEqual(state["step"], "confirm")
        self.assertTrue(turn("sahkan")["completed"])
        second = appointments.confirm_action(
            appointments.preview_action({"operation": "book", "patient_access": profile["patient_access"],
                "appointment_type": "followup", "slot_id": slots[2]["slot_id"]}, self.db)["token"], True, self.db)["appointment"]
        turn("Saya nak batalkan temu janji")
        multi = turn("0101")
        self.assertEqual(multi["step"], "choose_appointment")
        self.assertEqual(len(multi["choices"]), 2)
        self.assertEqual(turn("pilihan dua")["step"], "confirm")
        cancelled = turn("sahkan")
        self.assertTrue(cancelled["completed"])
        self.assertEqual(cancelled["appointment"]["appointment_id"], second["appointment_id"])
        self.assertEqual(cancelled["appointment"]["status"], "cancelled")
