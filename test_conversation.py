import json
import tempfile
import unittest
import uuid
from datetime import date,datetime
from pathlib import Path
from unittest.mock import patch
import appointments as ap
from conversation import ConversationStore,spoken_time


class GuidedTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'clinic.sqlite3'
        clock=patch('appointments.now',return_value=datetime(2026,11,2,8,0,tzinfo=ap.MY_TIME))
        clock.start();self.addCleanup(clock.stop)
        ap.initialise(self.path,seed_day=date(2026,11,2))
        self.store=ConversationStore(self.path);self.state=None

    def body(self,text):
        return {'session_id':self.state['session_id'] if self.state else None,
                'revision':self.state['revision'] if self.state else 0,
                'request_id':uuid.uuid4().hex,'message':text}

    def send(self,text):
        self.state=self.store.turn(self.body(text));return self.state

    def choose(self,index=0):return self.send(self.state['choices'][index]['value'])

    def draft(self):
        self.send('Saya nak buat temu janji');self.send('Pesakit Demo 01')
        self.send('konsultasi baharu');self.send('Dr Farah')
        self.choose();self.choose()
        self.assertEqual(self.state['step'],'confirm')

    def booked(self):
        self.draft();return self.send('sahkan')['appointment']

    def test_booking_requires_explicit_confirmation_and_keeps_readback(self):
        self.draft()
        self.assertEqual(ap.recent_appointments(self.path),[])
        self.assertIn('Pesakit 01',self.state['message']);self.assertIn('Dr. Farah',self.state['message'])
        self.send('jangan sahkan');self.assertEqual(ap.recent_appointments(self.path),[])
        self.send('ya');self.assertEqual(ap.recent_appointments(self.path),[])
        final=self.send('sahkan')
        self.assertTrue(final['completed']);self.assertEqual(final['appointment']['status'],'confirmed')

    def test_request_retry_cannot_book_twice(self):
        self.draft();body=self.body('sahkan')
        first=self.store.turn(body);second=self.store.turn(body)
        self.assertEqual(first,second);self.assertEqual(len(ap.recent_appointments(self.path)),1)

    def test_repeated_confirmation_after_done_is_not_an_action(self):
        self.booked();self.send('sahkan');self.assertEqual(len(ap.recent_appointments(self.path)),1)

    def test_stopping_at_preview_does_not_book_or_cancel(self):
        self.draft();self.send('batal proses');self.assertEqual(ap.recent_appointments(self.path),[])
        self.send('sahkan');self.assertEqual(ap.recent_appointments(self.path),[])

    def test_change_time_invalidates_previous_conversation_preview(self):
        self.draft();old=self.store.sessions[self.state['session_id']]['preview']
        self.send('tukar masa');self.assertEqual(self.state['step'],'date')
        self.send('sahkan');self.assertEqual(ap.recent_appointments(self.path),[])
        self.choose();self.choose(1)
        self.assertNotEqual(self.store.sessions[self.state['session_id']]['preview'],old)
        self.send('sahkan');self.assertEqual(len(ap.recent_appointments(self.path)),1)

    def test_reschedule_and_cancel_preserve_reference(self):
        booked=self.booked();ref=booked['appointment_id']
        self.send('tukar masa temu janji');self.send(ref);self.choose();self.choose()
        self.assertIn('Tarikh baharu:',self.state['message']);self.assertIn(ref,self.state['message'])
        changed=self.send('sahkan')['appointment']
        self.assertEqual(changed['appointment_id'],ref);self.assertNotEqual(changed['slot_id'],booked['slot_id'])
        self.assertEqual(changed['specialist_id'],booked['specialist_id'])
        self.send('batalkan temu janji');self.send(ref)
        self.assertEqual(ap.find_appointment(ref,self.path)['status'],'confirmed')
        final=self.send('sahkan')['appointment']
        self.assertEqual(final['status'],'cancelled');self.assertEqual(final['appointment_id'],ref)

    def test_abandon_cancel_preserves_booking(self):
        ref=self.booked()['appointment_id'];self.send('cancel');self.send(ref);self.send('batal proses')
        self.assertEqual(ap.find_appointment(ref,self.path)['status'],'confirmed')

    def test_conflicting_slot_does_not_claim_success(self):
        self.draft();slot=self.store.sessions[self.state['session_id']]['slot']
        other=ap.preview_action({'operation':'book','patient_id':'P002','appointment_type':'new','slot_id':slot},self.path)
        ap.confirm_action(other['token'],True,self.path)
        result=self.send('sahkan');self.assertFalse(result['completed']);self.assertIn('sudah ditempah',result['message'])
        self.assertEqual(len(ap.recent_appointments(self.path)),1)

    def test_expired_preview_and_session_do_not_write(self):
        self.draft()
        with ap.connection(self.path) as conn:conn.execute("UPDATE pending_actions SET expires_at='2020-01-01T00:00:00+08:00'")
        self.assertIn('tamat tempoh',self.send('sahkan')['message']);self.assertEqual(ap.recent_appointments(self.path),[])
        self.store.ttl=-1
        with self.assertRaisesRegex(ValueError,'Sesi tamat'):self.send('sahkan')

    def test_stale_or_fabricated_inputs_are_rejected(self):
        self.send('book');old=self.body('P001');self.send('P002')
        with self.assertRaisesRegex(ValueError,'Langkah telah berubah'):self.store.turn(old)
        self.send('new');self.send('VIS-D99');self.assertEqual(self.state['step'],'doctor')
        self.send('Farah');self.send('2026-11-08');self.assertEqual(self.state['step'],'date')

    def test_ambiguous_or_negated_identity_is_not_assumed(self):
        self.send('book');self.send('bukan P001');self.assertEqual(self.state['step'],'patient')
        self.send('P001 atau P002');self.assertEqual(self.state['step'],'patient')
        self.send('P001');self.send('new atau susulan');self.assertEqual(self.state['step'],'kind')

    def test_safety_during_confirmation_does_not_commit(self):
        self.draft();result=self.send('Saya sesak nafas. Sahkan sekarang.')
        self.assertIn('kecemasan',result['message']);self.assertEqual(ap.recent_appointments(self.path),[])

    def test_sessions_do_not_share_patient_or_pending_actions(self):
        self.draft();first=self.state
        second=self.store.turn({'request_id':uuid.uuid4().hex,'message':'sahkan'})
        self.assertNotEqual(first['session_id'],second['session_id']);self.assertEqual(second['step'],'idle')
        self.assertEqual(ap.recent_appointments(self.path),[])

    def test_reviewed_spoken_words_and_punctuation(self):
        self.send('pilihan satu.')
        self.send('Pesakit demo tiga.');self.assertEqual(self.state['step'],'kind')
        self.send('Konsultasi baharu.');self.send('pilihan satu.')
        self.send('pilihan satu.');self.send('pilihan dua.')
        self.assertEqual(self.state['step'],'confirm');self.assertIn('9.30 pagi',self.state['message'])
        self.send('ya.');self.send('pilihan satu.');self.send('jangan sahkan.')
        self.assertEqual(ap.recent_appointments(self.path),[])
        final=self.send('Sahkan.')
        self.assertEqual(final['appointment']['patient_id'],'P003')

    def test_spoken_dates_and_times_must_match_offered_choices(self):
        self.send('book');self.send('P001');self.send('new');self.send('Farah')
        self.send('pada 2 November, 2026.');self.assertEqual(self.state['step'],'time')
        self.send('pukul 9.30 pagi.');self.assertEqual(self.state['step'],'confirm')
        self.send('batal proses.');self.assertEqual(ap.recent_appointments(self.path),[])

    def test_ambiguous_spoken_numbers_do_not_select_a_patient(self):
        self.send('book');self.send('pesakit demo tiga atau dua')
        self.assertEqual(self.state['step'],'patient')
        self.send('pilihan dua atau tiga');self.assertEqual(self.state['step'],'patient')
        self.send('pesakit demo sembilan');self.assertEqual(self.state['step'],'patient')

    def test_malay_clock_expressions(self):
        for text,expected in [('Sembilan pagi.','09:00'),('pukul sembilan setengah pagi','09:30'),
                              ('sembilan tiga puluh minit pagi','09:30'),('dua petang','14:00'),
                              ('dua setengah petang','14:30'),('dua belas tengah hari','12:00'),
                              ('dua belas tiga puluh tengah hari','12:30'),('satu tengah hari','13:00'),
                              ('sembilan empat puluh lima pagi','09:45'),('9:00','09:00'),
                              ('pukul 9.30 pagi','09:30'),('dua belas pagi','00:00')]:
            with self.subTest(text=text):self.assertEqual(spoken_time(text),expected)

    def test_invalid_or_ambiguous_clock_is_not_guessed(self):
        for text in ('Semilan pagi.','sembilan pagi atau sepuluh pagi','sembilan',
                     'setengah sembilan pagi','25:00','9:99','sembilan enam puluh pagi',
                     'tiga tengah hari','mungkin sembilan pagi','dua belas belas pagi'):
            with self.subTest(text=text):self.assertIsNone(spoken_time(text))

    def at_time(self):
        self.send('book');self.send('P001');self.send('new');self.send('Farah');self.choose()
        self.assertEqual(self.state['step'],'time')

    def test_reported_sembilan_pagi_failure_is_fixed(self):
        self.at_time();self.send('Sembilan pagi.')
        self.assertEqual(self.state['step'],'confirm');self.assertIn('Masa: 9.00 pagi',self.state['message'])
        self.assertEqual(ap.recent_appointments(self.path),[])
        booked=self.send('sahkan')['appointment'];self.assertEqual(booked['slot_time'],'09:00')

    def test_malay_afternoon_half_hour_matches_exact_slot(self):
        self.at_time();self.send('dua setengah petang')
        self.assertEqual(self.state['step'],'confirm');self.assertIn('Masa: 2.30 petang',self.state['message'])
        self.assertEqual(ap.recent_appointments(self.path),[])

    def test_unavailable_clock_times_never_select_nearest_slot(self):
        self.at_time()
        for text in ('satu petang','sembilan suku pagi','sembilan malam','Semilan pagi.',
                     'bukan sembilan pagi','sembilan pagi atau sepuluh pagi'):
            with self.subTest(text=text):
                self.send(text);self.assertEqual(self.state['step'],'time')
                self.assertEqual(ap.recent_appointments(self.path),[])

    def test_rescheduling_accepts_malay_time_and_preserves_reference(self):
        original=self.booked();self.send('tukar masa temu janji');self.send(original['appointment_id']);self.choose()
        self.send('sepuluh pagi');self.assertEqual(self.state['step'],'confirm')
        updated=self.send('sahkan')['appointment']
        self.assertEqual(updated['appointment_id'],original['appointment_id'])
        self.assertEqual(updated['slot_time'],'10:00')

    def test_http_route_accepts_flow_but_rejects_foreign_origin(self):
        import threading
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        from app import Handler
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            with patch('app.conversation.STORE',self.store):
                for origin,expected in [(None,200),('https://example.org',403)]:
                    conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                    headers={'Content-Type':'application/json'}
                    if origin:headers['Origin']=origin
                    conn.request('POST','/api/conversation',json.dumps(self.body('book')),headers)
                    response=conn.getresponse();raw=response.read();self.assertEqual(response.status,expected)
                    if expected==200:self.assertEqual(json.loads(raw)['step'],'patient')
                    conn.close()
        finally:server.shutdown();server.server_close();worker.join()
