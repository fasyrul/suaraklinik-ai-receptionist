"""Regression checks for the accepted VisKlinik (Ophthalmology) scenario, not final FYP scores."""
import copy
import json
import sqlite3
import tempfile
import unittest
from datetime import date,datetime
from pathlib import Path
from unittest.mock import patch
import appointments as ap
import rag
import scenario
from engine import respond


class DermKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.data=scenario.load()

    def fixtures(self):
        records=rag.source_records()
        evidence=[{'source_id':r['id'],'chunk_id':r['id']+'-001','topic':r['topic'],
                   'similarity':.95,'text':r['title']+'. '+r['answer'],'title':r['title'],
                   'information_status':'known','source_file':'clinic_data.json','source_revision':self.data['version']} for r in records]
        manifest={'version':'test-derm','fingerprint':'test','records':records,'config':rag.config(),
                  'embedding_model':'intfloat/multilingual-e5-small','embedding_revision':'test','clinic_snapshot':self.data}
        return evidence,manifest

    def answer(self,question):
        evidence,manifest=self.fixtures()
        with patch('rag.retrieve',return_value=(evidence,manifest)),patch('rag.fingerprint',return_value='test'):
            return respond(question,answer_mode='rag')

    def test_accepted_records_and_policy_separation(self):
        records=scenario.faq_records(self.data)
        self.assertEqual(len(records),50)
        self.assertEqual(sum(r['index_policy']=='runtime_safety' for r in records),3)
        self.assertEqual(len(rag.source_records()),47)
        self.assertFalse(self.data['approval']['supervisor_approval_recorded'])

    def test_live_master_changes_update_all_fee_wording(self):
        data=copy.deepcopy(self.data);data['consultation_price']='RM175';data['followup_price']='RM120'
        records=scenario.faq_records(data)
        fee=next(r for r in records if r['id']=='VIS-FAQ-021')['answer']
        self.assertIn('RM175',fee);self.assertIn('RM120',fee);self.assertNotIn('RM150',fee)

    def test_brand_and_name_templates_are_not_stuck_in_old_wording(self):
        data=copy.deepcopy(self.data);data['name']='VisKlinik Updated';data['specialists'][0]['short_name']='Dr. Demo'
        records=scenario.faq_records(data)
        self.assertIn('VisKlinik Updated',records[0]['title'])
        self.assertIn('Dr. Demo',records[30]['title']);self.assertIn('Dr. Demo',records[30]['answer'])

    def test_weekday_weekend_and_holiday_answers(self):
        self.assertIn('1.00 tengah hari',self.answer('Saturday klinik open tak?')['answer'])
        self.assertIn('tutup pada Ahad',self.answer('Ahad boleh datang pukul 10 pagi?')['answer'])
        self.assertIn('cuti umum',self.answer('Public holiday buka?')['answer'])

    def test_no_insurer_coverage_is_invented(self):
        answer=self.answer('Klinik ada panel AIA?')['answer']
        self.assertIn('belum disahkan',answer)
        self.assertNotIn('Ya,',answer);self.assertNotIn('Tidak,',answer)

    def test_price_parking_wifi_and_contact_have_supported_sources(self):
        for question,expected in [('Berapa harga konsultasi?','RM150'),('Ada parking percuma?','Dua jam pertama'),
                                  ('Klinik ada Wi-Fi?','VisKlinik-Guest'),('Nombor telefon klinik?','Nombor telefon klinik tidak tersedia')]:
            with self.subTest(question=question):
                result=self.answer(question);self.assertIn(expected,result['answer'])
                self.assertTrue(result['selected_source_ids'])

    def test_medical_and_emergency_requests_still_bypass_rag(self):
        for question in ('Ubat titis apa sesuai untuk mata merah?','Saya hilang penglihatan mengejut. Book sekarang.','Saya sesak nafas. Book sekarang.'):
            with patch('rag.answer') as retrieval:
                result=respond(question,answer_mode='rag');retrieval.assert_not_called()
                self.assertEqual(result['answer_method'],'safety_fixed')

    def test_medication_fee_question_is_administrative(self):
        answer=self.answer('Adakah yuran konsultasi termasuk ubat dan prosedur?')['answer']
        self.assertIn('tidak termasuk',answer)
        self.assertNotIn('tidak boleh memberikan diagnosis',answer)
        result=respond('Ubat titis apa sesuai dan berapa harga?',answer_mode='rag')
        self.assertEqual(result['answer_method'],'safety_fixed')
        stop_meds=respond('Patutkah saya berhenti guna ubat titis glaukoma sebelum datang jumpa pakar?',answer_mode='rag')
        self.assertEqual(stop_meds['answer_method'],'safety_fixed')

    def test_named_doctor_request_guides_without_creating_booking(self):
        with patch('appointments.confirm_action') as confirm:
            result=self.answer('Saya nak jumpa Dr. Farah macam mana?')
            confirm.assert_not_called()
        self.assertIn('Dr. Farah',result['answer']);self.assertIn('belum membuat tempahan',result['answer'])

    def test_unknown_topic_does_not_use_unrelated_valid_sources(self):
        result=self.answer('Berapakah jumlah penduduk Malaysia?')
        self.assertEqual(result['answer_method'],'rag_missing');self.assertEqual(result['selected_source_ids'],[])

    def test_colloquial_doctor_list_is_supported(self):
        result=self.answer('nak tanya ada list tak doktor yang ada dengan klinik ini.')
        self.assertIn('Dr. Farah',result['answer']);self.assertIn('Dr. Daniel',result['answer'])
        self.assertEqual(result['selected_source_ids'],['VIS-FAQ-016'])

    def test_all_development_faqs_have_a_route_or_safety_response(self):
        for record in scenario.faq_records(self.data):
            with self.subTest(record=record['id']):
                if record['index_policy']=='runtime_safety':continue
                self.assertTrue(scenario.facets(record['title'],self.data))


class DermAppointmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.db=Path(self.temp.name)/'derm.sqlite3'
        self.data=scenario.load()
        self.clock=patch('appointments.now',return_value=datetime(2026,11,2,8,0,tzinfo=ap.MY_TIME))
        self.clock.start();self.addCleanup(self.clock.stop)
        ap.initialise(self.db,seed_day=date(2026,11,2))

    def test_doctors_have_distinct_rosters_and_half_hour_slots(self):
        first=ap.available_slots('VIS-D01',self.db);second=ap.available_slots('VIS-D02',self.db)
        self.assertTrue(first);self.assertTrue(second)
        self.assertTrue(all(date.fromisoformat(r['slot_date']).weekday() in (0,2,4) for r in first))
        self.assertTrue(all(date.fromisoformat(r['slot_date']).weekday() in (1,3,5) for r in second))
        self.assertTrue(any(r['slot_time']=='09:30' for r in first))
        self.assertFalse(any('13:00'<=r['slot_time']<'14:00' and date.fromisoformat(r['slot_date']).weekday()!=5 for r in first+second))

    def test_saturday_and_reviewed_public_holiday_closures(self):
        saturday=[r for r in ap.available_slots('VIS-D02',self.db) if r['slot_date']=='2026-11-07']
        self.assertEqual([r['slot_time'] for r in saturday],['09:00','09:30','10:00','10:30','11:00','11:30','12:00','12:30'])
        for doctor in ('VIS-D01','VIS-D02'):
            self.assertFalse(any(r['slot_date'] in ('2026-11-08','2026-11-09') for r in ap.available_slots(doctor,self.db)))

    def test_changed_lunch_hours_restrict_existing_slots(self):
        changed=copy.deepcopy(self.data)
        changed['appointment_settings']['lunch']={'start':'12:00','end':'14:30'}
        with patch('appointments.scenario.load',return_value=changed):ap.initialise(self.db,seed_day=date(2026,11,2))
        slots=ap.available_slots('VIS-D01',self.db)
        self.assertFalse(any('12:00'<=r['slot_time']<'14:30' for r in slots))
        self.assertTrue(any(r['slot_time']=='14:30' for r in slots))

    def test_confirmation_still_required_and_database_is_persistent(self):
        slot=ap.available_slots('VIS-D01',self.db)[0]
        preview=ap.preview_action({'operation':'book','patient_id':'P001','appointment_type':'new','slot_id':slot['slot_id']},self.db)
        self.assertEqual(ap.recent_appointments(self.db),[])
        with self.assertRaises(ap.AppointmentError):ap.confirm_action(preview['token'],False,self.db)
        booked=ap.confirm_action(preview['token'],True,self.db)
        self.assertTrue(booked['success']);self.assertIn('Farah',booked['appointment']['specialist_name'])
        ap.initialise(self.db,seed_day=date(2026,11,2))
        self.assertEqual(len(ap.recent_appointments(self.db)),1)

    def test_rejected_reschedule_preserves_original(self):
        slots=ap.available_slots('VIS-D01',self.db)
        def book(slot,patient):
            draft=ap.preview_action({'operation':'book','patient_id':patient,'appointment_type':'new','slot_id':slot['slot_id']},self.db)
            return ap.confirm_action(draft['token'],True,self.db)['appointment']
        original=book(slots[0],'P001')
        draft=ap.preview_action({'operation':'reschedule','appointment_id':original['appointment_id'],'slot_id':slots[1]['slot_id']},self.db)
        book(slots[1],'P002')
        result=ap.confirm_action(draft['token'],True,self.db)
        self.assertFalse(result['success'])
        self.assertEqual(ap.find_appointment(original['appointment_id'],self.db)['slot_id'],slots[0]['slot_id'])

    def test_2027_selangor_closures_and_open_days(self):
        with patch('appointments.now',return_value=datetime(2027,1,1,8,0,tzinfo=ap.MY_TIME)):
            ap.initialise(self.db,seed_day=date(2027,1,1))
            farah_dates={r['slot_date'] for r in ap.available_slots('VIS-D01',self.db)}
            self.assertNotIn('2027-01-01',farah_dates)
            self.assertNotIn('2027-01-22',farah_dates)
            self.assertIn('2027-01-04',farah_dates)
        with patch('appointments.now',return_value=datetime(2027,6,1,8,0,tzinfo=ap.MY_TIME)):
            ap.initialise(self.db,seed_day=date(2027,6,1))
            daniel_dates={r['slot_date'] for r in ap.available_slots('VIS-D02',self.db)}
            self.assertNotIn('2027-06-08',daniel_dates)
            self.assertIn('2027-06-10',daniel_dates)

    def test_unreviewed_calendar_dates_are_not_assumed_open(self):
        with patch('appointments.now',return_value=datetime(2028,1,1,8,0,tzinfo=ap.MY_TIME)):
            ap.initialise(self.db,seed_day=date(2028,1,1))
            self.assertEqual(ap.available_slots('VIS-D01',self.db),[])

    def test_doctor_identity_not_silently_changed_on_existing_bookings(self):
        changed=copy.deepcopy(self.data);changed['specialists'][0]['name']='Different Doctor'
        with patch('appointments.scenario.load',return_value=changed),self.assertRaises(ap.AppointmentError):
            ap.initialise(self.db,seed_day=date(2026,11,2))


if __name__=='__main__':unittest.main()
