import tempfile
import json
import unittest
from pathlib import Path
from datetime import datetime, date
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import appointments as ap

class AppointmentTests(unittest.TestCase):
    def setUp(self):
        legacy=json.loads((Path(__file__).parent/'test_fixtures/legacy_clinic.json').read_text())
        policy=patch('appointments.scenario.load',return_value=legacy)
        policy.start();self.addCleanup(policy.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name)/'clinic.sqlite3'
        self.clock = patch('appointments.now', return_value=datetime(2030,1,7,8,0,tzinfo=ap.MY_TIME))
        self.clock.start()
        ap.initialise(self.db, seed_day=date(2030,1,7))
        self.slots = ap.available_slots('S001',self.db)

    def tearDown(self):
        self.clock.stop()
        self.temp.cleanup()

    def draft(self, slot=None, patient='P001'):
        return ap.preview_action({'operation':'book','patient_id':patient,'appointment_type':'new','slot_id':(slot or self.slots[0])['slot_id']}, self.db)

    def book(self, slot=None, patient='P001'):
        result = ap.confirm_action(self.draft(slot,patient)['token'],True,self.db)
        self.assertTrue(result['success'])
        return result['appointment']

    def test_preview_does_not_book_and_confirmation_is_required(self):
        draft = self.draft()
        self.assertEqual(len(ap.recent_appointments(self.db)),0)
        for invalid in (False,None,'true',1):
            with self.assertRaises(ap.AppointmentError):
                ap.confirm_action(draft['token'],invalid,self.db)
        self.assertEqual(len(ap.recent_appointments(self.db)),0)
        result = ap.confirm_action(draft['token'],True,self.db)
        self.assertTrue(result['success'])
        self.assertEqual(result['appointment']['status'],'confirmed')

    def test_duplicate_confirmation_is_idempotent(self):
        draft = self.draft()
        first = ap.confirm_action(draft['token'],True,self.db)
        again = ap.confirm_action(draft['token'],True,self.db)
        self.assertTrue(again['replayed'])
        self.assertEqual(first['appointment']['appointment_id'],again['appointment']['appointment_id'])
        self.assertEqual(len(ap.recent_appointments(self.db)),1)

    def test_two_concurrent_confirmations_cannot_book_same_slot(self):
        drafts = [self.draft(patient='P001'),self.draft(patient='P002')]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda d:ap.confirm_action(d['token'],True,self.db),drafts))
        self.assertEqual(sum(r['success'] for r in results),1)
        self.assertEqual(len(ap.recent_appointments(self.db)),1)

    def test_slot_taken_after_preview_rejects_second_booking(self):
        draft = self.draft()
        other = self.book(patient='P002')
        result = ap.confirm_action(draft['token'],True,self.db)
        self.assertFalse(result['success'])
        self.assertEqual(ap.find_appointment(other['appointment_id'],self.db)['status'],'confirmed')

    def test_cancellation_releases_slot_and_persists(self):
        record = self.book()
        draft = ap.preview_action({'operation':'cancel','appointment_id':record['appointment_id']},self.db)
        self.assertEqual(ap.find_appointment(record['appointment_id'],self.db)['status'],'confirmed')
        result = ap.confirm_action(draft['token'],True,self.db)
        self.assertEqual(result['appointment']['status'],'cancelled')
        self.assertIn(record['slot_id'],[s['slot_id'] for s in ap.available_slots('S001',self.db)])
        new = self.book(patient='P002')
        self.assertNotEqual(new['appointment_id'],record['appointment_id'])

    def test_reschedule_moves_same_record_and_releases_old_slot(self):
        record = self.book()
        draft = ap.preview_action({'operation':'reschedule','appointment_id':record['appointment_id'],'slot_id':self.slots[1]['slot_id']},self.db)
        self.assertEqual(ap.find_appointment(record['appointment_id'],self.db)['slot_id'],record['slot_id'])
        result = ap.confirm_action(draft['token'],True,self.db)
        self.assertTrue(result['success'])
        self.assertEqual(result['appointment']['appointment_id'],record['appointment_id'])
        self.assertEqual(result['appointment']['slot_id'],self.slots[1]['slot_id'])
        self.assertIn(record['slot_id'],[s['slot_id'] for s in ap.available_slots('S001',self.db)])

    def test_reschedule_conflict_preserves_original_booking(self):
        record = self.book()
        draft = ap.preview_action({'operation':'reschedule','appointment_id':record['appointment_id'],'slot_id':self.slots[1]['slot_id']},self.db)
        self.book(slot=self.slots[1],patient='P002')
        result = ap.confirm_action(draft['token'],True,self.db)
        self.assertFalse(result['success'])
        after = ap.find_appointment(record['appointment_id'],self.db)
        self.assertEqual(after['slot_id'],record['slot_id'])
        self.assertEqual(after['status'],'confirmed')
        self.assertEqual(after['version'],record['version'])

    def test_unexpected_failure_after_write_rolls_back(self):
        record = self.book()
        draft = ap.preview_action({'operation':'reschedule','appointment_id':record['appointment_id'],'slot_id':self.slots[1]['slot_id']},self.db)
        with patch('appointments._audit',side_effect=RuntimeError('simulated log failure')):
            with self.assertRaises(RuntimeError):
                ap.confirm_action(draft['token'],True,self.db)
        after = ap.find_appointment(record['appointment_id'],self.db)
        self.assertEqual(after['slot_id'],record['slot_id'])
        self.assertEqual(after['version'],record['version'])
        self.assertTrue(ap.confirm_action(draft['token'],True,self.db)['success'])

    def test_stale_confirmation_cannot_revive_cancelled_record(self):
        record = self.book()
        old = ap.preview_action({'operation':'reschedule','appointment_id':record['appointment_id'],'slot_id':self.slots[1]['slot_id']},self.db)
        cancel = ap.preview_action({'operation':'cancel','appointment_id':record['appointment_id']},self.db)
        ap.confirm_action(cancel['token'],True,self.db)
        result = ap.confirm_action(old['token'],True,self.db)
        self.assertFalse(result['success'])
        self.assertEqual(ap.find_appointment(record['appointment_id'],self.db)['status'],'cancelled')

    def test_expired_preview_does_not_write(self):
        draft = self.draft()
        with ap.connection(self.db) as conn:
            conn.execute("UPDATE pending_actions SET expires_at='2000-01-01T00:00:00+08:00' WHERE token=?",(draft['token'],))
        self.assertFalse(ap.confirm_action(draft['token'],True,self.db)['success'])
        self.assertEqual(len(ap.recent_appointments(self.db)),0)

    def test_invalid_references_and_cross_specialist_reschedule(self):
        for reference in ('',"' OR 1=1 --",'A-FFFFFFFFFF'):
            with self.assertRaises(ap.AppointmentError):
                ap.find_appointment(reference,self.db)
        record = self.book()
        other_slot = ap.available_slots('S002',self.db)[0]
        with self.assertRaises(ap.AppointmentError):
            ap.preview_action({'operation':'reschedule','appointment_id':record['appointment_id'],'slot_id':other_slot['slot_id']},self.db)

    def test_only_future_weekday_slots_and_persistence_after_initialise(self):
        self.assertTrue(all(date.fromisoformat(s['slot_date']).weekday()<5 for s in self.slots))
        record = self.book()
        ap.initialise(self.db,seed_day=date(2030,1,7))
        self.assertEqual(ap.find_appointment(record['appointment_id'],self.db)['status'],'confirmed')
        with patch('appointments.now', return_value=datetime(2030,1,7,10,30,tzinfo=ap.MY_TIME)):
            self.assertNotIn(self.slots[0]['slot_id'],[s['slot_id'] for s in ap.available_slots('S001',self.db)])

if __name__=='__main__':
    unittest.main(verbosity=2)
