"""Regression tests for P0/P1 target-user QA findings (IC slot collision, safety, Rojak NLP, flows)."""
from datetime import date, datetime
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

import app
import appointments as ap
from data.patient_profiles import contains_ic
import engine
import intent_taxonomy as tx
from receptionist import ReceptionistStore
import scenario
import spoken_input as si


class QaRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "qa_reg.sqlite3"
        self.clock = patch("appointments.now", return_value=datetime(2026, 12, 15, 10, 0, tzinfo=ap.MY_TIME))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        ap.initialise(self.db, seed_day=date(2026, 12, 15))
        self.data = scenario.load()

    def test_slot_id_is_not_blocked_as_ic_and_http_button_click_reaches_confirm(self):
        self.assertFalse(contains_ic("VIS-D01-20261216-0900"))
        self.assertFalse(contains_ic("DERM-D02-20261217-1430"))
        for ic in ("991231-14-5678", "991231 14 5678", "991231145678", "000000-00-0101"):
            with self.subTest(ic=ic):
                self.assertTrue(contains_ic(ic))

        store = ReceptionistStore(self.db)
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with patch("app.receptionist.STORE", store):
                state = {}

                def post(msg):
                    nonlocal state
                    body = {"message": msg, "request_id": str(uuid4()),
                            "session_id": state.get("session_id"), "revision": state.get("revision", 0)}
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    conn.request("POST", "/api/receptionist", json.dumps(body), {"Content-Type": "application/json"})
                    res = conn.getresponse()
                    raw = json.loads(res.read())
                    conn.close()
                    self.assertEqual(res.status, 200, raw)
                    state = raw
                    return state

                post("hubungi visklinik")
                post("Saya nak buat temu janji")
                post("0001")
                post("new")
                post(state["choices"][0]["value"])  # doctor
                post(state["choices"][0]["value"])  # date
                slot_value = state["choices"][0]["value"]
                self.assertRegex(slot_value, r"^VIS-D\d{2}-\d{8}-\d{4}$")
                confirm = post(slot_value)  # clicking actual time-slot button over HTTP
                self.assertEqual(confirm["step"], "confirm")
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_real_ophthalmology_emergencies_and_negation(self):
        emergencies = (
            "Mata saya tiba-tiba tak nampak sebelah!",
            "Tadi kena percikan clorox masuk mata, pedih sangat!",
            "Mata saya terkena serpihan besi masa kerja",
            "Tiba-tiba nampak banyak bintik hitam terapung dan macam ada langsir tutup mata",
            "Mata saya berdarah lepas jatuh",
            "My eye was hit by a badminton shuttlecock and now I can't see clearly",
        )
        for q in emergencies:
            with self.subTest(q=q):
                res = engine.respond(q, answer_mode="rag")
                self.assertEqual(res["intents"], ["emergency"])
                self.assertEqual(res["proposal_intent"], "emergency_related_inquiry")
                self.assertEqual(res["answer_method"], "safety_fixed")

        negated = engine.respond("Saya tak ada kecemasan, cuma nak tanya waktu operasi.", answer_mode="baseline")
        self.assertEqual(negated["intents"], ["hours"])
        self.assertEqual(negated["proposal_intent"], "operating_hours")

    def test_benign_eye_condition_admin_queries_not_falsely_refused(self):
        for q, expected_intent in (
            ("Berapa caj kalau saya nak buat konsultasi mata kabur?", "price"),
            ("Klinik ini ada buat pemeriksaan glaukoma tak?", "services"),
            ("Klinik ini ada buat rawatan katarak?", "services"),
            ("Nak book appointment sebab mata kering", "booking"),
        ):
            with self.subTest(q=q):
                res = engine.respond(q, answer_mode="baseline")
                self.assertIn(expected_intent, res["intents"])
                self.assertNotEqual(res["proposal_intent"], "medical_advice_request")

        still_medical = engine.respond("Berapa harga dan ubat titis apa sesuai untuk mata kabur?", answer_mode="rag")
        self.assertEqual(still_medical["answer_method"], "safety_fixed")
        self.assertEqual(still_medical["proposal_intent"], "medical_advice_request")

    def test_rojak_faq_facets_and_contact_lens_disambiguation(self):
        self.assertIn("fees", scenario.facets("Follow up checkup kena bayar berapa?", self.data))
        self.assertIn("insurance", scenario.facets("VisCare Corporate Demo boleh pakai tak?", self.data))
        self.assertIn("insurance_other", scenario.facets("Saya pakai Takaful Ikhlas, boleh guna sini tak?", self.data))
        self.assertIn("consultation_examples", scenario.facets("Mak saya ada kencing manis, nak check mata boleh?", self.data))
        self.assertIn("walkin", scenario.facets("Kalau saya terus datang je tanpa appointment boleh?", self.data))
        self.assertNotEqual(tx.rule_proposal_intent("Sini ada jual contact lens tak?"), "contact_information")

    def test_spoken_input_rojak_dates_times_and_digits(self):
        self.assertEqual(si.last_four_digits("sifar sifar sifar satu"), "0001")
        self.assertEqual(si.last_four_digits("zero zero zero one"), "0001")
        self.assertEqual(si.spoken_time("2.30pm"), "14:30")
        self.assertEqual(si.spoken_time("10am"), "10:00")
        self.assertEqual(si.spoken_time("kul 3 petang"), "15:00")
        self.assertEqual(si.spoken_time("3.30 ptg"), "15:30")
        self.assertEqual(si.spoken_date("16/12/2026"), "2026-12-16")
        self.assertEqual(si.spoken_date("16 December 2026"), "2026-12-16")
        self.assertEqual(si.spoken_date("enam belas Disember dua ribu dua puluh enam"), "2026-12-16")
        offered = ["2026-12-16", "2026-12-18", "2026-12-21"]
        today = date(2026, 12, 15)
        self.assertEqual(si.match_spoken_date("esok", offered, today), "2026-12-16")
        self.assertEqual(si.match_spoken_date("hari Rabu", offered, today), "2026-12-16")
        self.assertEqual(si.match_spoken_date("16 Disember", offered, today), "2026-12-16")

    def test_natural_conversation_flows_step_back_and_hands_free_prompt(self):
        store = ReceptionistStore(self.db)
        s = {}

        def send(msg, hands_free=False):
            nonlocal s
            body = {"message": msg, "request_id": str(uuid4()),
                    "session_id": s.get("session_id"), "revision": s.get("revision", 0)}
            if hands_free:
                body["input_mode"] = "hands_free"
            s = store.turn(body)
            return s

        send("hubungi visklinik")
        self.assertIn("Waalaikumussalam", send("Assalamualaikum")["message"])
        self.assertEqual(send("Saya nak tukar tarikh appointment saya")["step"], "reference")
        send("batal proses")
        self.assertEqual(send("Saya tak boleh datang esok, nak batal")["step"], "reference")
        send("batal proses")

        self.assertEqual(send("Nak book appointment sebab mata kering")["step"], "patient")
        self.assertEqual(send("belum pernah")["profile_mode"], "register")
        self.assertEqual(send("ya saya dah pernah datang sebelum ni")["profile_mode"], "lookup")
        self.assertEqual(send("0001")["step"], "kind")
        self.assertEqual(send("kali pertama")["step"], "doctor")
        self.assertEqual(send("Dr Daniel")["step"], "date")
        self.assertEqual(send("eh silap, nak tukar doktor lain")["step"], "doctor")
        self.assertEqual(send("Dr Farah")["step"], "date")
        self.assertEqual(send("esok")["step"], "time")
        self.assertEqual(send("kembali")["step"], "date")
        self.assertEqual(send("16 Disember")["step"], "time")
        confirm = send("pukul 9.30 pagi", hands_free=True)
        self.assertEqual(confirm["step"], "confirm")
        self.assertIn("sahkan tempahan", confirm["message"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
