"""Software checks for the proposal's 12-class intent taxonomy and dataset integrity."""
import csv
import io
import json
import re
import unicodedata
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from data.csv_exports import export_csv
from engine import respond
import intent_taxonomy as tx


class ProposalIntentTests(unittest.TestCase):
    def test_twelve_proposal_classes_are_defined(self):
        self.assertEqual(len(tx.PROPOSAL_INTENTS), 12)
        self.assertEqual(len(set(tx.PROPOSAL_INTENTS)), 12)

    def test_all_twelve_classes_route_by_rules(self):
        cases = [
            ("Klinik buka pukul berapa?", "operating_hours"),
            ("Bila Dr Farah ada klinik?", "specialist_availability"),
            ("Apakah perkhidmatan pakar mata yang ditawarkan?", "service_inquiry"),
            ("Klinik terima panel Prudential tak?", "panel_inquiry"),
            ("Saya nak book appointment dengan Dr Farah.", "appointment_booking"),
            ("Saya nak cancel appointment saya esok.", "appointment_cancellation"),
            ("Boleh reschedule temu janji saya ke hari Sabtu?", "appointment_rescheduling"),
            ("VisKlinik terletak di mana?", "clinic_location"),
            ("Apa nombor telefon dan WhatsApp klinik?", "contact_information"),
            ("Ubat titis apa yang sesuai untuk mata merah?", "medical_advice_request"),
            ("Saya hilang penglihatan mengejut dan sakit mata teruk!", "emergency_related_inquiry"),
            ("Cuaca esok macam mana?", "out_of_scope_inquiry"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(tx.rule_proposal_intent(text), expected)

    def test_safety_priority_and_admin_carveouts(self):
        self.assertEqual(
            tx.rule_proposal_intent("Saya sesak nafas, tolong cancel appointment!"),
            "emergency_related_inquiry",
        )
        self.assertEqual(
            tx.rule_proposal_intent("Krim apa sesuai dan klinik buka pukul berapa?"),
            "medical_advice_request",
        )
        # Explicit VisKlinik administrative fee question mentioning ubat stays administrative.
        result = respond("Adakah yuran konsultasi termasuk ubat dan prosedur?")
        self.assertEqual(result["intents"], ["price"])
        self.assertEqual(result["proposal_intent"], "service_inquiry")
        # Non-clinic booking and administrative panel/schedule edge cases.
        self.assertEqual(tx.rule_proposal_intent("Boleh tempah hotel untuk saya?"), "out_of_scope_inquiry")
        self.assertEqual(tx.rule_proposal_intent("Boleh check specialist schedule for petang ini?"), "specialist_availability")
        self.assertEqual(tx.rule_proposal_intent("Bolehkah saya guna kad perubatan syarikat untuk rawatan di sini?"), "panel_inquiry")

    def test_lm_12class_output_validation(self):
        valid = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"intent": "contact_information"})}}]}
        with patch("engine.lm_request", return_value=valid):
            self.assertEqual(tx.classify_proposal_with_lm("Hubungi siapa?", "qwen"), "contact_information")
        for body, finish in (
            ("contact_information", "stop"),
            (json.dumps({"intent": "contact_information", "extra": 1}), "stop"),
            (json.dumps({"intent": "not_a_class"}), "stop"),
            (json.dumps({"intent": "panel_inquiry"}), "length"),
        ):
            with self.subTest(body=body, finish=finish):
                bad = {"choices": [{"finish_reason": finish, "message": {"content": body}}]}
                with patch("engine.lm_request", return_value=bad), self.assertRaises((ValueError, KeyError, TypeError)):
                    tx.classify_proposal_with_lm("soalan", "qwen")

    def test_respond_and_csv_export_include_proposal_intent(self):
        result = respond("Saya nak cancel appointment saya")
        self.assertEqual(result["intents"], ["booking"])
        self.assertEqual(result["proposal_intent"], "appointment_cancellation")
        self.assertEqual(result["proposal_intent_route"], "rules")
        raw = export_csv([result]).decode("utf-8-sig")
        row = next(csv.DictReader(io.StringIO(raw)))
        self.assertEqual(row["proposal_intent"], "appointment_cancellation")
        self.assertEqual(row["proposal_intent_route"], "rules")

    def test_240_row_dataset_matches_proposal_plan_if_present(self):
        dataset = Path(__file__).resolve().parents[2] / "06_Datasets" / "intent_dataset_12class_240.csv"
        if not dataset.is_file():
            self.skipTest("240-row dataset file not present in this checkout")
        with dataset.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 240)
        self.assertEqual(Counter(r["dataset_split"] for r in rows), {"development": 120, "validation": 60, "test": 60})
        self.assertEqual(Counter(r["language_type"] for r in rows), {"Bahasa Melayu": 120, "Code-mixed": 120})
        self.assertEqual(set(r["proposal_intent"] for r in rows), set(tx.PROPOSAL_INTENTS))
        for label in tx.PROPOSAL_INTENTS:
            subset = [r for r in rows if r["proposal_intent"] == label]
            self.assertEqual(len(subset), 20)
            self.assertEqual(Counter(r["dataset_split"] for r in subset), {"development": 10, "validation": 5, "test": 5})
            self.assertEqual(Counter(r["language_type"] for r in subset), {"Bahasa Melayu": 10, "Code-mixed": 10})
        normalized = [re.sub(r"\s+", " ", unicodedata.normalize("NFKC", r["utterance_text"]).casefold()).strip() for r in rows]
        self.assertEqual(len(normalized), len(set(normalized)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
